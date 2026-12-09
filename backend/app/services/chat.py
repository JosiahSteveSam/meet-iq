"""Scoped, grounded conversations (Tech Design §6.4–6.6, API Contract §7).

Each question runs: scope resolution → optional follow-up rewrite → hybrid retrieval → evidence
assembly → validated generation. No SQL transaction is held across a model call; the exchange is
saved atomically only after the answer and its citations validate.
"""

import json
import logging
import threading
import time
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import Select, delete, func, select
from sqlalchemy.orm import Session

from app.core.container import Container
from app.core.errors import AppError, ErrorCode
from app.core.logging import request_id_var
from app.models.tables import (
    ChatMessage,
    ChatSession,
    ChunkTurnSpan,
    Meeting,
    MessageCitation,
    TranscriptTurn,
    utc_now,
)
from app.prompts.answer import build_answer_messages
from app.prompts.rewrite import build_rewrite_messages, parse_rewrite
from app.providers.base import LLMProvider
from app.rag.citations import ValidatedCitation, validate_answer
from app.rag.evidence import EvidenceItem, MeetingRef, SpanRef, TurnRef, assemble_evidence
from app.rag.fusion import RetrievedChunk
from app.schemas.chat import (
    DEFAULT_SESSION_TITLE,
    CitationOut,
    DiagnosticsOut,
    ExchangeOut,
    MessageOut,
    ScopeOut,
    SessionOut,
)
from app.services.meetings import REDACTION_NOTICE
from app.services.retrieval import RetrievalService
from app.services.structured import generate_validated

logger = logging.getLogger("meetiq.chat")

NO_READY_MEETINGS = "I couldn't find any ready meetings in this conversation's scope."
NO_EVIDENCE = "I couldn't find anything in these meetings that answers this question."
TITLE_MAX_CHARS = 60
REWRITE_MAX_TOKENS = 400

_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


@contextmanager
def session_lock(session_id: str) -> Iterator[None]:
    """Hold a conversation's single generation slot, or fail fast with 409 RESOURCE_BUSY."""
    with _LOCKS_GUARD:
        lock = _LOCKS.setdefault(session_id, threading.Lock())
    if not lock.acquire(blocking=False):
        raise AppError(
            ErrorCode.RESOURCE_BUSY,
            "An answer is already being generated in this conversation.",
            409,
            retryable=True,
        )
    try:
        yield
    finally:
        lock.release()


@dataclass(frozen=True)
class _Draft:
    content: str
    answer_status: str
    model_id: str | None
    citations: list[ValidatedCitation]
    diagnostics: dict[str, Any] | None


class ChatService:
    def __init__(self, container: Container) -> None:
        self.c = container
        self.retrieval = RetrievalService(container)

    # ---- sessions -----------------------------------------------------------------------

    def create_session(
        self,
        title: str | None,
        scope_type: Literal["all", "selected"],
        meeting_ids: list[str],
    ) -> SessionOut:
        if len(meeting_ids) > self.c.settings.selected_meetings_max:
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                f"Select at most {self.c.settings.selected_meetings_max} meetings.",
                422,
            )
        with self.c.session_factory.begin() as session:
            if meeting_ids:
                found = set(
                    session.scalars(
                        select(Meeting.id).where(
                            Meeting.id.in_(meeting_ids), Meeting.status != "deleting"
                        )
                    )
                )
                if any(mid not in found for mid in meeting_ids):
                    raise _not_found("One or more selected meetings were not found.")
            row = ChatSession(
                title=title or DEFAULT_SESSION_TITLE,
                scope_type=scope_type,
                meeting_ids_json=json.dumps(meeting_ids),
            )
            session.add(row)
            session.flush()
            return self._session_out(session, row)

    def get_session(self, session_id: str) -> SessionOut:
        with self.c.session_factory() as session:
            return self._session_out(session, self._session_row(session, session_id))

    def list_sessions(self, limit: int, offset: int) -> tuple[list[SessionOut], int]:
        with self.c.session_factory() as session:
            total = session.scalar(select(func.count()).select_from(ChatSession)) or 0
            rows = session.scalars(
                select(ChatSession)
                .order_by(ChatSession.updated_at.desc(), ChatSession.id)
                .limit(limit)
                .offset(offset)
            )
            return [self._session_out(session, row) for row in rows], total

    def delete_session(self, session_id: str) -> None:
        with session_lock(session_id):
            with self.c.session_factory.begin() as session:
                # Messages and citations cascade in SQLite; meetings are untouched.
                session.execute(delete(ChatSession).where(ChatSession.id == session_id))
            with _LOCKS_GUARD:
                _LOCKS.pop(session_id, None)

    # ---- messages -----------------------------------------------------------------------

    def list_messages(
        self, session_id: str, limit: int, offset: int
    ) -> tuple[list[MessageOut], int]:
        with self.c.session_factory() as session:
            self._session_row(session, session_id)
            total = (
                session.scalar(
                    select(func.count())
                    .select_from(ChatMessage)
                    .where(ChatMessage.session_id == session_id)
                )
                or 0
            )
            rows = list(
                session.scalars(
                    select(ChatMessage)
                    .where(ChatMessage.session_id == session_id)
                    .order_by(ChatMessage.ordinal)
                    .limit(limit)
                    .offset(offset)
                )
            )
            return self._message_outs(session, rows), total

    def ask(self, session_id: str, client_message_id: str, content: str) -> ExchangeOut:
        question = content.strip()
        if not question or len(question) > self.c.settings.question_max_chars:
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                f"Questions must be 1-{self.c.settings.question_max_chars} characters.",
                422,
            )
        with self.c.session_factory() as session:
            row = self._session_row(session, session_id)
            scope_type, scope_ids = row.scope_type, json.loads(row.meeting_ids_json)
        # Completed replays never wait for, or trigger, a model call.
        replay = self._replay(session_id, client_message_id, question)
        if replay is not None:
            return replay
        with session_lock(session_id):
            replay = self._replay(session_id, client_message_id, question)
            if replay is not None:
                return replay
            with self.c.session_factory() as session:
                self._session_row(session, session_id)  # deleted while we waited: 404
            draft = self._answer(session_id, scope_type, scope_ids, question)
            return self._save(session_id, client_message_id, question, draft)

    # ---- answering ----------------------------------------------------------------------

    def _answer(
        self, session_id: str, scope_type: str, scope_ids: list[str], question: str
    ) -> _Draft:
        settings = self.c.settings
        allowed = self.retrieval.ready_meeting_ids(self._scope_ids(scope_type, scope_ids))
        if not allowed:
            logger.info("chat abstained", extra={"reason": "no_ready_meetings"})
            return _Draft(NO_READY_MEETINGS, "insufficient_evidence", None, [], None)
        llm = self.c.llm
        if llm is None:
            raise AppError(
                ErrorCode.PROVIDER_NOT_CONFIGURED,
                "No language model is configured. Set LLM_API_KEY on the server.",
                503,
            )

        stage_ms: dict[str, float] = {}
        history = self._history(session_id)
        standalone: str | None = None
        if history:
            started = time.perf_counter()
            standalone = self._rewrite(llm, question, history)
            stage_ms["rewrite"] = _elapsed_ms(started)

        started = time.perf_counter()
        sparse_query = f"{question} {standalone}" if standalone else question
        result = self.retrieval.search(standalone or question, sparse_query, allowed)
        evidence = self._evidence(result.chunks)
        stage_ms["retrieve"] = _elapsed_ms(started)
        if not evidence:
            logger.info(
                "chat abstained",
                extra={"reason": "no_evidence", "candidate_counts": result.candidate_counts},
            )
            diagnostics = self._diagnostics(None, stage_ms, result.candidate_counts, [], None)
            return _Draft(NO_EVIDENCE, "insufficient_evidence", None, [], diagnostics)

        started = time.perf_counter()
        (answer, citations), llm_result = generate_validated(
            llm,
            build_answer_messages(question, evidence, history),
            settings.llm_max_output_tokens,
            lambda raw: validate_answer(raw, evidence),
        )
        stage_ms["generate"] = _elapsed_ms(started)
        usage = {
            "input_tokens": llm_result.input_tokens,
            "output_tokens": llm_result.output_tokens,
        }
        # Metadata only: never the question, evidence, prompt or answer text.
        logger.info(
            "chat answered",
            extra={
                "stage_ms": stage_ms,
                "candidate_counts": result.candidate_counts,
                "evidence_items": len(evidence),
                "answer_status": answer.answer_status,
                "citations": len(citations),
                "model_id": llm_result.model_id,
                **usage,
            },
        )
        diagnostics = self._diagnostics(
            llm_result.model_id, stage_ms, result.candidate_counts, result.chunks, usage
        )
        return _Draft(
            answer.answer, answer.answer_status, llm_result.model_id, citations, diagnostics
        )

    def _rewrite(
        self, llm: LLMProvider, question: str, history: list[tuple[str, str]]
    ) -> str | None:
        try:
            result = llm.generate(build_rewrite_messages(question, history), REWRITE_MAX_TOKENS)
            return parse_rewrite(result.content)
        except (AppError, ValueError) as exc:
            # Retrieval still runs on the original question; history still reaches the answer.
            logger.warning(
                "follow-up rewrite failed; using original question",
                extra={"error_type": type(exc).__name__},
            )
            return None

    def _scope_ids(self, scope_type: str, scope_ids: list[str]) -> list[str]:
        if scope_type == "selected":
            return scope_ids
        with self.c.session_factory() as session:
            return list(session.scalars(select(Meeting.id).where(Meeting.status == "ready")))

    def _history(self, session_id: str) -> list[tuple[str, str]]:
        limit = self.c.settings.chat_history_exchanges
        if limit == 0:
            return []
        with self.c.session_factory() as session:
            pending_deletion = _cites_deleting_meeting()
            answers = list(
                session.scalars(
                    select(ChatMessage)
                    .where(
                        ChatMessage.session_id == session_id,
                        ChatMessage.role == "assistant",
                        ChatMessage.status == "ready",
                        ChatMessage.id.not_in(pending_deletion),
                    )
                    .order_by(ChatMessage.ordinal.desc())
                    .limit(limit)
                )
            )
            questions = {
                m.id: m.content
                for m in session.scalars(
                    select(ChatMessage).where(
                        ChatMessage.id.in_([a.reply_to_id for a in answers if a.reply_to_id])
                    )
                )
            }
        return [
            (questions[a.reply_to_id], a.content)
            for a in reversed(answers)
            if a.reply_to_id in questions
        ]

    def _evidence(self, chunks: list[RetrievedChunk]) -> list[EvidenceItem]:
        if not chunks:
            return []
        with self.c.session_factory() as session:
            span_rows = session.scalars(
                select(ChunkTurnSpan)
                .where(ChunkTurnSpan.chunk_id.in_([c.chunk_id for c in chunks]))
                .order_by(ChunkTurnSpan.chunk_id, ChunkTurnSpan.ordinal)
            ).all()
            spans = [SpanRef(s.chunk_id, s.turn_id, s.char_start, s.char_end) for s in span_rows]
            turns = {
                t.id: TurnRef(t.id, t.meeting_id, t.speaker, t.start_ms, t.text)
                for t in session.scalars(
                    select(TranscriptTurn).where(TranscriptTurn.id.in_({s.turn_id for s in spans}))
                )
            }
            meetings = {
                m.id: MeetingRef(m.id, m.title, m.meeting_date)
                for m in session.scalars(
                    select(Meeting).where(Meeting.id.in_({t.meeting_id for t in turns.values()}))
                )
            }
        return assemble_evidence(
            chunks,
            [s for s in spans if s.turn_id in turns],
            turns,
            meetings,
            self.c.count_tokens,
            self.c.settings.evidence_token_budget,
        )

    def _diagnostics(
        self,
        model_id: str | None,
        stage_ms: dict[str, float],
        counts: dict[str, int],
        chunks: list[RetrievedChunk],
        usage: dict[str, int | None] | None,
    ) -> dict[str, Any] | None:
        if not self.c.settings.debug_retrieval:
            return None
        return {
            "request_id": request_id_var.get(),
            "retrieval_mode": "hybrid",
            "model_id": model_id,
            "stage_ms": stage_ms,
            "candidate_counts": counts,
            "selected_chunks": [
                {
                    "chunk_id": c.chunk_id,
                    "meeting_id": c.meeting_id,
                    "dense_rank": c.dense_rank,
                    "sparse_rank": c.sparse_rank,
                    "fused_score": c.fused_score,
                }
                for c in chunks
            ],
            "usage": usage,
        }

    # ---- persistence --------------------------------------------------------------------

    def _replay(self, session_id: str, client_message_id: str, question: str) -> ExchangeOut | None:
        with self.c.session_factory() as session:
            user = session.scalar(
                select(ChatMessage).where(
                    ChatMessage.session_id == session_id,
                    ChatMessage.client_message_id == client_message_id,
                )
            )
            if user is None:
                return None
            if user.content != question:
                raise AppError(
                    ErrorCode.MESSAGE_ID_CONFLICT,
                    "This message ID was already used for a different question.",
                    409,
                )
            assistant = session.scalar(
                select(ChatMessage).where(ChatMessage.reply_to_id == user.id)
            )
            if assistant is None:  # exchanges are saved atomically; a lone question is corrupt
                raise AppError(ErrorCode.INVALID_STATE, "The stored exchange is incomplete.", 409)
            user_out, assistant_out = self._message_outs(session, [user, assistant])
            return ExchangeOut(user=user_out, assistant=assistant_out)

    def _save(
        self, session_id: str, client_message_id: str, question: str, draft: _Draft
    ) -> ExchangeOut:
        with self.c.session_factory.begin() as session:
            session_row = self._session_row(session, session_id)
            cited = {c.evidence.turn_id for c in draft.citations}
            if cited:
                live = set(
                    session.scalars(
                        select(TranscriptTurn.id)
                        .join(Meeting, Meeting.id == TranscriptTurn.meeting_id)
                        .where(TranscriptTurn.id.in_(cited), Meeting.status == "ready")
                    )
                )
                if live != cited:
                    raise AppError(
                        ErrorCode.SOURCE_CHANGED,
                        "A source meeting changed while the answer was generated. Ask again.",
                        409,
                        retryable=True,
                    )
            last = session.scalar(
                select(func.max(ChatMessage.ordinal)).where(ChatMessage.session_id == session_id)
            )
            ordinal = 0 if last is None else last + 1
            user = ChatMessage(
                session_id=session_id,
                ordinal=ordinal,
                role="user",
                content=question,
                status="ready",
                client_message_id=client_message_id,
            )
            session.add(user)
            session.flush()
            assistant = ChatMessage(
                session_id=session_id,
                ordinal=ordinal + 1,
                role="assistant",
                content=draft.content,
                status="ready",
                reply_to_id=user.id,
                answer_status=draft.answer_status,
                model_id=draft.model_id,
                diagnostics_json=json.dumps(draft.diagnostics) if draft.diagnostics else None,
            )
            session.add(assistant)
            session.flush()
            for citation in draft.citations:
                session.add(
                    MessageCitation(
                        message_id=assistant.id,
                        citation_number=citation.number,
                        turn_id=citation.evidence.turn_id,
                        char_start=citation.evidence.char_start,
                        char_end=citation.evidence.char_end,
                    )
                )
            if session_row.title == DEFAULT_SESSION_TITLE:
                session_row.title = _title_from(question)
            session_row.updated_at = utc_now()
            session.flush()
            user_out, assistant_out = self._message_outs(session, [user, assistant])
            return ExchangeOut(user=user_out, assistant=assistant_out)

    # ---- mapping ------------------------------------------------------------------------

    def _session_row(self, session: Session, session_id: str) -> ChatSession:
        row = session.get(ChatSession, session_id)
        if row is None:
            raise _not_found("Conversation not found.")
        return row

    def _session_out(self, session: Session, row: ChatSession) -> SessionOut:
        scope_ids: list[str] = json.loads(row.meeting_ids_json)
        if row.scope_type == "all":
            available = list(
                session.scalars(
                    select(Meeting.id)
                    .where(Meeting.status == "ready")
                    .order_by(Meeting.created_at.desc(), Meeting.id)
                )
            )
        else:
            ready = set(
                session.scalars(
                    select(Meeting.id).where(Meeting.id.in_(scope_ids), Meeting.status == "ready")
                )
            )
            available = [mid for mid in scope_ids if mid in ready]
        return SessionOut(
            id=row.id,
            title=row.title,
            scope=ScopeOut(type=row.scope_type, meeting_ids=scope_ids),
            available_meeting_ids=available,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    def _message_outs(self, session: Session, rows: list[ChatMessage]) -> list[MessageOut]:
        rows_by_id = [row.id for row in rows]
        citations: dict[str, list[CitationOut]] = defaultdict(list)
        masked: set[str] = set()
        cite_rows = session.execute(
            select(MessageCitation, TranscriptTurn, Meeting)
            .join(TranscriptTurn, TranscriptTurn.id == MessageCitation.turn_id)
            .join(Meeting, Meeting.id == TranscriptTurn.meeting_id)
            .where(MessageCitation.message_id.in_(rows_by_id))
            .order_by(MessageCitation.message_id, MessageCitation.citation_number)
        ).all()
        for cite, turn, meeting in cite_rows:
            if meeting.status == "deleting":
                masked.add(cite.message_id)
            citations[cite.message_id].append(
                CitationOut(
                    number=cite.citation_number,
                    meeting_id=meeting.id,
                    meeting_title=meeting.title,
                    meeting_date=meeting.meeting_date,
                    turn_id=turn.id,
                    speaker=turn.speaker,
                    start_ms=turn.start_ms,
                    end_ms=turn.end_ms,
                    char_start=cite.char_start,
                    char_end=cite.char_end,
                    # Rebuilt from canonical SQL text, never from model output.
                    excerpt=turn.text[cite.char_start : cite.char_end],
                )
            )
        return [self._message_out(row, citations[row.id], row.id in masked) for row in rows]

    def _message_out(
        self, row: ChatMessage, citations: list[CitationOut], masked: bool
    ) -> MessageOut:
        redacted = row.status == "redacted" or masked
        diagnostics = None
        if not redacted and self.c.settings.debug_retrieval and row.diagnostics_json:
            diagnostics = DiagnosticsOut.model_validate_json(row.diagnostics_json)
        return MessageOut(
            id=row.id,
            session_id=row.session_id,
            ordinal=row.ordinal,
            role=row.role,
            content=REDACTION_NOTICE if redacted else row.content,
            status="redacted" if redacted else row.status,
            client_message_id=row.client_message_id,
            reply_to_id=row.reply_to_id,
            answer_status=None if redacted else row.answer_status,
            model_id=None if redacted else row.model_id,
            error_code=None,
            citations=[] if redacted else citations,
            diagnostics=diagnostics,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )


def _cites_deleting_meeting() -> Select[tuple[str]]:
    return (
        select(MessageCitation.message_id)
        .join(TranscriptTurn, TranscriptTurn.id == MessageCitation.turn_id)
        .join(Meeting, Meeting.id == TranscriptTurn.meeting_id)
        .where(Meeting.status == "deleting")
    )


def _title_from(question: str) -> str:
    title = " ".join(question.split())
    if len(title) <= TITLE_MAX_CHARS:
        return title
    return title[: TITLE_MAX_CHARS - 1].rstrip() + "…"


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 1)


def _not_found(message: str) -> AppError:
    return AppError(ErrorCode.NOT_FOUND, message, 404)
