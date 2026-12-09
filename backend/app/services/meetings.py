"""Meeting lifecycle: import, index, retry, delete and read (Backend Schema §5, MVP form).

SQLite is canonical. Indexing rebuilds a meeting's chunks and vectors from its stored turns;
only `ready` meetings are ever searchable, so a meeting being rebuilt is never retrieved.
"""

import json
import logging
import threading
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePosixPath
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.container import Container
from app.core.errors import AppError, ErrorCode
from app.models.tables import (
    ChatMessage,
    Chunk,
    ChunkTurnSpan,
    Meeting,
    MeetingInsight,
    MessageCitation,
    TranscriptTurn,
    utc_now,
)
from app.rag.chunker import build_index_text, chunk_turns, render_spans
from app.rag.parser import ParsedTurn, TranscriptParseError, parse_transcript
from app.repositories.vector_store import ChunkPoint
from app.schemas.audio import DraftMeetingIn
from app.schemas.common import ErrorBody
from app.schemas.meetings import DemoOutcome, LifecycleOut, MeetingOut, TurnOut, UploadOutcome

logger = logging.getLogger("meetiq.meetings")

# One embedded-index owner per process: serialize every index/delete mutation.
INDEX_LOCK = threading.Lock()
# Separate from INDEX_LOCK (not reentrant): demo loading calls index_meeting while held.
DEMO_LOCK = threading.Lock()
EMBED_BATCH = 32
REDACTION_NOTICE = "This answer was removed because a source meeting was deleted."
UNKNOWN_SPEAKER = "Unknown"


@dataclass(frozen=True)
class UploadInput:
    filename: str
    data: bytes
    title: str | None = None
    meeting_date: date | None = None


class MeetingService:
    def __init__(self, container: Container) -> None:
        self.c = container

    # ---- import -------------------------------------------------------------------------

    def import_uploads(self, items: list[UploadInput]) -> list[UploadOutcome]:
        return [self._import_one(item) for item in items]

    def load_demo(self) -> list[DemoOutcome]:
        """Load the sample meetings through the normal ingestion path; stable keys dedupe."""
        sample_dir = self.c.settings.sample_data_dir
        manifest = json.loads((sample_dir / "manifest.json").read_text(encoding="utf-8"))
        with DEMO_LOCK:
            return [self._load_demo_entry(sample_dir, entry) for entry in manifest]

    def _load_demo_entry(self, sample_dir: Path, entry: dict[str, str]) -> DemoOutcome:
        key = entry["demo_key"]
        with self.c.session_factory() as session:
            existing = session.scalar(select(Meeting).where(Meeting.demo_key == key))
        if existing is not None:
            if existing.status == "deleting":
                error = ErrorBody(
                    code=ErrorCode.RESOURCE_BUSY,
                    message="This sample meeting is being deleted. Retry after deletion.",
                    retryable=True,
                    details={},
                )
                return DemoOutcome(demo_key=key, outcome="failed", meeting_id=None, error=error)
            return DemoOutcome(demo_key=key, outcome="existing", meeting_id=existing.id, error=None)

        raw = (sample_dir / entry["file"]).read_bytes()
        meeting_id = self.create_meeting(
            title=entry["title"],
            meeting_date=entry["meeting_date"],
            source_type="demo",
            source_filename=entry["file"],
            demo_key=key,
            raw_text=raw.decode("utf-8-sig"),
            turns=parse_transcript(raw),
        )
        self.index_meeting(meeting_id)
        if self._get_row(meeting_id).status == "ready":
            return DemoOutcome(demo_key=key, outcome="created", meeting_id=meeting_id, error=None)
        error = ErrorBody(
            code=ErrorCode.INDEX_FAILED,
            message="The sample meeting was saved but could not be indexed. Retry indexing.",
            retryable=True,
            details={},
        )
        return DemoOutcome(demo_key=key, outcome="failed", meeting_id=meeting_id, error=error)

    def create_from_draft(self, draft: DraftMeetingIn) -> MeetingOut | LifecycleOut:
        """Save a reviewed audio draft as a meeting and index it (API Contract §4.5)."""
        raw_text = (
            "\n".join(f"[{_hms(t.start_ms)}] {t.speaker}: {t.text}" for t in draft.turns) + "\n"
        )
        if len(raw_text.encode("utf-8")) > self.c.settings.upload_max_bytes:
            raise AppError(
                ErrorCode.PAYLOAD_TOO_LARGE,
                "The transcript is too large.",
                413,
                details={"max_bytes": self.c.settings.upload_max_bytes},
            )
        meeting_id = self.create_meeting(
            title=draft.title,
            meeting_date=draft.meeting_date.isoformat() if draft.meeting_date else None,
            source_type=draft.source_type,
            source_filename=None,
            demo_key=None,
            raw_text=raw_text,
            turns=[
                ParsedTurn(
                    ordinal=i, speaker=t.speaker, start_ms=t.start_ms, text=t.text, end_ms=t.end_ms
                )
                for i, t in enumerate(draft.turns)
            ],
            duration_ms=draft.duration_ms,
        )
        self.index_meeting(meeting_id)
        return self.get(meeting_id)

    def _import_one(self, item: UploadInput) -> UploadOutcome:
        filename = sanitize_filename(item.filename)
        rejected = self._validate_upload(filename, item.data)
        if rejected is not None:
            return UploadOutcome(
                filename=filename, outcome="rejected", meeting_id=None, error=rejected
            )
        try:
            turns = parse_transcript(item.data)
        except TranscriptParseError as exc:
            details = {"line": exc.line} if exc.line is not None else {}
            error = ErrorBody(
                code=ErrorCode.INVALID_TRANSCRIPT,
                message=exc.message,
                retryable=False,
                details=details,
            )
            return UploadOutcome(
                filename=filename, outcome="rejected", meeting_id=None, error=error
            )

        meeting_id = self.create_meeting(
            title=item.title or default_title(filename),
            meeting_date=item.meeting_date.isoformat() if item.meeting_date else None,
            source_type="uploaded",
            source_filename=filename,
            demo_key=None,
            raw_text=item.data.decode("utf-8-sig"),
            turns=turns,
        )
        self.index_meeting(meeting_id)
        meeting = self._get_row(meeting_id)
        if meeting.status == "ready":
            return UploadOutcome(
                filename=filename, outcome="ready", meeting_id=meeting_id, error=None
            )
        error = ErrorBody(
            code=ErrorCode.INDEX_FAILED,
            message="The transcript was saved but could not be indexed. Retry indexing.",
            retryable=True,
            details={},
        )
        return UploadOutcome(
            filename=filename, outcome="failed", meeting_id=meeting_id, error=error
        )

    def _validate_upload(self, filename: str, data: bytes) -> ErrorBody | None:
        if not filename.lower().endswith(".txt"):
            return ErrorBody(
                code=ErrorCode.UNSUPPORTED_MEDIA,
                message="Only .txt transcripts are supported.",
                retryable=False,
                details={},
            )
        limit = self.c.settings.upload_max_bytes
        if len(data) > limit:
            return ErrorBody(
                code=ErrorCode.PAYLOAD_TOO_LARGE,
                message=f"The file exceeds the {limit} byte limit.",
                retryable=False,
                details={"max_bytes": limit},
            )
        return None

    def create_meeting(
        self,
        *,
        title: str,
        meeting_date: str | None,
        source_type: str,
        source_filename: str | None,
        demo_key: str | None,
        raw_text: str,
        turns: list[ParsedTurn],
        duration_ms: int | None = None,
    ) -> str:
        with self.c.session_factory.begin() as session:
            meeting = Meeting(
                title=title,
                meeting_date=meeting_date,
                source_type=source_type,
                source_filename=source_filename,
                demo_key=demo_key,
                raw_transcript=raw_text,
                duration_ms=duration_ms,
                status="indexing",
            )
            session.add(meeting)
            session.flush()
            session.add_all(
                TranscriptTurn(
                    meeting_id=meeting.id,
                    ordinal=t.ordinal,
                    speaker=t.speaker,
                    start_ms=t.start_ms,
                    end_ms=t.end_ms,
                    text=t.text,
                )
                for t in turns
            )
            session.add(MeetingInsight(meeting_id=meeting.id, status="pending"))
            return meeting.id

    # ---- indexing -----------------------------------------------------------------------

    def index_meeting(self, meeting_id: str) -> None:
        """Rebuild the meeting's chunks and vectors; ends `ready` or `failed`, never raises."""
        with INDEX_LOCK:
            try:
                self._rebuild_index(meeting_id)
            except Exception:  # any failure leaves canonical data intact and a retryable state
                logger.exception("indexing failed", extra={"meeting_id": meeting_id})
                self._mark_index_failed(meeting_id)

    def _rebuild_index(self, meeting_id: str) -> None:
        settings = self.c.settings
        with self.c.session_factory.begin() as session:
            meeting = session.get(Meeting, meeting_id)
            if meeting is None or meeting.status == "deleting":
                return
            meeting.status, meeting.error_code = "indexing", None
            title, meeting_date, source_type = (
                meeting.title,
                meeting.meeting_date,
                meeting.source_type,
            )
            turns = list(_turns(session, meeting_id))
            session.execute(delete(Chunk).where(Chunk.meeting_id == meeting_id))
        self.c.vector_store.delete_meeting(meeting_id)

        prefix_tokens = self.c.count_tokens(build_index_text(title, meeting_date, ""))
        drafts = chunk_turns(
            turns,
            self.c.count_tokens,
            target_tokens=settings.chunk_target_tokens,
            max_tokens=settings.chunk_max_tokens - prefix_tokens,
            overlap_turns=settings.chunk_overlap_turns,
        )
        by_ordinal = {t.ordinal: t for t in turns}
        texts = [
            build_index_text(title, meeting_date, render_spans(by_ordinal, d.spans)) for d in drafts
        ]
        dense: list[list[float]] = []
        sparse = []
        for start in range(0, len(texts), EMBED_BATCH):  # no DB transaction held while embedding
            batch = texts[start : start + EMBED_BATCH]
            dense.extend(self.c.dense.embed_documents(batch))
            sparse.extend(self.c.sparse.embed_documents(batch))

        points: list[ChunkPoint] = []
        with self.c.session_factory.begin() as session:
            for draft, text, d_vec, s_vec in zip(drafts, texts, dense, sparse, strict=True):
                chunk_turns_ = [by_ordinal[s.turn_ordinal] for s in draft.spans]
                ends = [t.end_ms for t in chunk_turns_]
                chunk = Chunk(
                    id=str(uuid5(NAMESPACE_URL, f"{meeting_id}:{draft.ordinal}")),
                    meeting_id=meeting_id,
                    ordinal=draft.ordinal,
                    index_text=text,
                    token_count=self.c.count_tokens(text),
                    start_ms=min(t.start_ms for t in chunk_turns_),
                    end_ms=None if None in ends else max(e for e in ends if e is not None),
                )
                session.add(chunk)
                session.add_all(
                    ChunkTurnSpan(
                        chunk_id=chunk.id,
                        ordinal=i,
                        turn_id=by_ordinal[s.turn_ordinal].id,
                        char_start=s.char_start,
                        char_end=s.char_end,
                    )
                    for i, s in enumerate(draft.spans)
                )
                points.append(
                    ChunkPoint(
                        chunk_id=chunk.id,
                        meeting_id=meeting_id,
                        dense=d_vec,
                        sparse=s_vec,
                        payload={
                            "chunk_position": draft.ordinal,
                            "meeting_date": meeting_date,
                            "speakers": sorted({t.speaker for t in chunk_turns_}),
                            "start_ms": chunk.start_ms,
                            "end_ms": chunk.end_ms,
                            "source_type": source_type,
                        },
                    )
                )
        for start in range(0, len(points), EMBED_BATCH):
            self.c.vector_store.upsert(points[start : start + EMBED_BATCH])

        indexed = self.c.vector_store.count_meeting(meeting_id)
        if indexed != len(points):
            raise RuntimeError(f"index verification failed: {indexed} != {len(points)}")
        with self.c.session_factory.begin() as session:
            meeting = session.get(Meeting, meeting_id)
            if meeting is not None and meeting.status == "indexing":
                meeting.status, meeting.error_code = "ready", None

    def _mark_index_failed(self, meeting_id: str) -> None:
        try:
            self.c.vector_store.delete_meeting(meeting_id)
        except Exception:  # best-effort cleanup; failed meetings are never searched anyway
            logger.warning("partial index cleanup failed", exc_info=True)
        with self.c.session_factory.begin() as session:
            meeting = session.get(Meeting, meeting_id)
            if meeting is not None and meeting.status != "deleting":
                meeting.status, meeting.error_code = "failed", ErrorCode.INDEX_FAILED.value

    def retry(self, meeting_id: str) -> MeetingOut | LifecycleOut:
        meeting = self._get_row(meeting_id)
        if meeting.status == "deleting":
            raise AppError(ErrorCode.INVALID_STATE, "The meeting is being deleted.", 409)
        if meeting.status == "indexing":
            raise AppError(ErrorCode.RESOURCE_BUSY, "The meeting is already indexing.", 409)
        if meeting.status == "failed":
            self.index_meeting(meeting_id)
        return self.get(meeting_id)

    # ---- deletion -----------------------------------------------------------------------

    def delete(self, meeting_id: str) -> None:
        with INDEX_LOCK:
            with self.c.session_factory.begin() as session:
                meeting = session.get(Meeting, meeting_id)
                if meeting is None:
                    return
                # Excluded from retrieval and source access before any physical cleanup.
                meeting.status, meeting.error_code = "deleting", None
            try:
                self.c.vector_store.delete_meeting(meeting_id)
                if self.c.vector_store.count_meeting(meeting_id) != 0:
                    raise RuntimeError("vectors remain after delete")
            except Exception as exc:  # stays excluded; DELETE can be retried
                logger.exception("meeting vector cleanup failed", extra={"meeting_id": meeting_id})
                with self.c.session_factory.begin() as session:
                    meeting = session.get(Meeting, meeting_id)
                    if meeting is not None:
                        meeting.error_code = ErrorCode.DELETE_FAILED.value
                raise AppError(
                    ErrorCode.DELETE_FAILED,
                    "The meeting could not be fully deleted. Retry the deletion.",
                    503,
                    retryable=True,
                ) from exc
            with self.c.session_factory.begin() as session:
                cited = (
                    select(MessageCitation.message_id)
                    .join(TranscriptTurn, TranscriptTurn.id == MessageCitation.turn_id)
                    .where(TranscriptTurn.meeting_id == meeting_id)
                )
                redacted = list(session.scalars(cited.distinct()))
                # The whole answer is withdrawn, including citations into other meetings.
                session.execute(
                    delete(MessageCitation).where(MessageCitation.message_id.in_(redacted))
                )
                session.execute(
                    update(ChatMessage)
                    .where(ChatMessage.id.in_(redacted))
                    .values(
                        status="redacted",
                        content=REDACTION_NOTICE,
                        answer_status=None,
                        model_id=None,
                        diagnostics_json=None,
                        updated_at=utc_now(),
                    )
                )
                session.execute(delete(Meeting).where(Meeting.id == meeting_id))

    # ---- reads --------------------------------------------------------------------------

    def get(self, meeting_id: str) -> MeetingOut | LifecycleOut:
        with self.c.session_factory() as session:
            meeting = session.get(Meeting, meeting_id)
            if meeting is None:
                raise _not_found()
            return _to_out(session, meeting)

    def list_meetings(
        self, q: str | None, limit: int, offset: int
    ) -> tuple[list[MeetingOut | LifecycleOut], int]:
        with self.c.session_factory() as session:
            query = select(Meeting)
            if q:
                # Deleting entries are hidden from title search so metadata never leaks.
                query = query.where(
                    func.lower(Meeting.title).contains(q.lower()), Meeting.status != "deleting"
                )
            total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
            rows = session.scalars(
                query.order_by(Meeting.created_at.desc(), Meeting.id).limit(limit).offset(offset)
            ).all()
            return [_to_out(session, m) for m in rows], total

    def transcript(self, meeting_id: str, limit: int, offset: int) -> tuple[list[TurnOut], int]:
        with self.c.session_factory() as session:
            meeting = session.get(Meeting, meeting_id)
            if meeting is None:
                raise _not_found()
            if meeting.status == "deleting":
                raise AppError(ErrorCode.INVALID_STATE, "The meeting is being deleted.", 409)
            total = (
                session.scalar(select(func.count()).where(TranscriptTurn.meeting_id == meeting_id))
                or 0
            )
            rows = session.scalars(
                select(TranscriptTurn)
                .where(TranscriptTurn.meeting_id == meeting_id)
                .order_by(TranscriptTurn.ordinal)
                .limit(limit)
                .offset(offset)
            ).all()
            return [TurnOut.model_validate(r, from_attributes=True) for r in rows], total

    def _get_row(self, meeting_id: str) -> Meeting:
        with self.c.session_factory() as session:
            meeting = session.get(Meeting, meeting_id)
            if meeting is None:
                raise _not_found()
            return meeting


def sanitize_filename(name: str) -> str:
    base = PurePosixPath(name.replace("\\", "/")).name.strip()
    return base[:255] or "transcript.txt"


def default_title(filename: str) -> str:
    stem = PurePosixPath(filename).stem.strip()
    return stem[:200] or "Untitled meeting"


def _turns(session: Session, meeting_id: str) -> list[TranscriptTurn]:
    return list(
        session.scalars(
            select(TranscriptTurn)
            .where(TranscriptTurn.meeting_id == meeting_id)
            .order_by(TranscriptTurn.ordinal)
        )
    )


def _to_out(session: Session, meeting: Meeting) -> MeetingOut | LifecycleOut:
    if meeting.status == "deleting":
        return LifecycleOut(
            id=meeting.id,
            status="deleting",
            error_code=meeting.error_code,
            updated_at=meeting.updated_at,
        )
    speakers = session.execute(
        select(TranscriptTurn.speaker, func.min(TranscriptTurn.ordinal))
        .where(TranscriptTurn.meeting_id == meeting.id)
        .group_by(TranscriptTurn.speaker)
        .order_by(func.min(TranscriptTurn.ordinal))
    ).all()
    turn_count = (
        session.scalar(select(func.count()).where(TranscriptTurn.meeting_id == meeting.id)) or 0
    )
    insight = session.get(MeetingInsight, meeting.id)
    return MeetingOut(
        id=meeting.id,
        title=meeting.title,
        meeting_date=meeting.meeting_date,
        source_type=meeting.source_type,  # type: ignore[arg-type]  # SQL CHECK guarantees values
        source_filename=meeting.source_filename,
        duration_ms=meeting.duration_ms,
        participants=[s for s, _ in speakers if s != UNKNOWN_SPEAKER],
        turn_count=turn_count,
        status=meeting.status,  # type: ignore[arg-type]
        insights_status=insight.status if insight else "pending",  # type: ignore[arg-type]
        error_code=meeting.error_code,
        created_at=meeting.created_at,
        updated_at=meeting.updated_at,
    )


def _not_found() -> AppError:
    return AppError(ErrorCode.NOT_FOUND, "Meeting not found.", 404)


def _hms(ms: int) -> str:
    seconds = ms // 1000
    return f"{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"
