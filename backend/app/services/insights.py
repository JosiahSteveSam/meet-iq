"""Source-linked meeting insights (Tech Design §6.6, Backend Schema §3.5).

Single pass over the transcript within INSIGHTS_TOKEN_BUDGET (plan deviation: no batching).
Turns beyond the budget are not sent; the result is then `partial` with honest coverage.
The model cites `T{ordinal}` labels; only labels of processed turns map to real turn IDs.
"""

import logging

from pydantic import ValidationError
from sqlalchemy import select, update

from app.core.container import Container
from app.core.errors import AppError, ErrorCode
from app.models.tables import Meeting, MeetingInsight, TranscriptTurn, utc_now
from app.prompts.insights import (
    INSIGHTS_PROMPT_VERSION,
    build_insights_messages,
    format_turn_line,
    turn_label,
)
from app.schemas.insights import Coverage, ExtractedInsights, InsightOut, InsightsContent
from app.services.structured import generate_validated

logger = logging.getLogger("meetiq.insights")

# Insights return several lists; reasoning tokens share this budget (see LLM_REASONING_EFFORT).
INSIGHTS_MAX_OUTPUT_TOKENS = 2500
_SECTIONS = ("topics", "decisions", "action_items", "blockers", "open_questions")


class InsightsService:
    def __init__(self, container: Container) -> None:
        self.c = container

    def get(self, meeting_id: str) -> InsightOut:
        with self.c.session_factory() as session:
            meeting = self._meeting(session, meeting_id)
            insight = session.get(MeetingInsight, meeting_id)
            return _to_out(meeting_id, insight, show_content=meeting.status == "ready")

    def generate(self, meeting_id: str) -> InsightOut:
        llm = self.c.llm
        with self.c.session_factory.begin() as session:
            meeting = self._meeting(session, meeting_id)
            if meeting.status != "ready":
                raise AppError(
                    ErrorCode.INVALID_STATE,
                    "Insights can be generated only for a ready meeting.",
                    409,
                )
            if llm is None:
                raise AppError(
                    ErrorCode.PROVIDER_NOT_CONFIGURED,
                    "No language model is configured. Set LLM_API_KEY on the server.",
                    503,
                )
            if session.get(MeetingInsight, meeting_id) is None:
                session.add(MeetingInsight(meeting_id=meeting_id, status="pending"))
                session.flush()
            # Conditional update: two concurrent requests cannot both claim the generation.
            claimed = session.execute(
                update(MeetingInsight)
                .where(
                    MeetingInsight.meeting_id == meeting_id,
                    MeetingInsight.status != "generating",
                )
                .values(status="generating", error_code=None, updated_at=utc_now())
            ).rowcount
            if claimed != 1:
                raise AppError(
                    ErrorCode.RESOURCE_BUSY,
                    "Insights are already being generated for this meeting.",
                    409,
                    retryable=True,
                )
            title, meeting_date = meeting.title, meeting.meeting_date
            turns = [
                (t.id, t.ordinal, t.speaker, t.start_ms, t.text)
                for t in session.scalars(
                    select(TranscriptTurn)
                    .where(TranscriptTurn.meeting_id == meeting_id)
                    .order_by(TranscriptTurn.ordinal)
                )
            ]

        try:
            lines, labels = self._budgeted_lines(turns)
            extracted, result = generate_validated(
                llm,
                build_insights_messages(title, meeting_date, lines),
                INSIGHTS_MAX_OUTPUT_TOKENS,
                lambda raw: _validate(raw, labels),
            )
        except AppError as exc:
            self._mark_failed(meeting_id, exc.code)
            raise
        except Exception:
            self._mark_failed(meeting_id, ErrorCode.INTERNAL_ERROR.value)
            raise

        content = InsightsContent(
            **extracted.model_dump(),
            coverage=Coverage(processed_turns=len(labels), total_turns=len(turns)),
        )
        status = "ready" if len(labels) == len(turns) else "partial"
        with self.c.session_factory.begin() as session:
            meeting = session.get(Meeting, meeting_id)
            insight = session.get(MeetingInsight, meeting_id)
            if meeting is None or insight is None or meeting.status != "ready":
                raise AppError(
                    ErrorCode.SOURCE_CHANGED,
                    "The meeting changed while insights were generated.",
                    409,
                )
            insight.status = status
            insight.content_json = content.model_dump_json()
            insight.model_id = result.model_id
            insight.prompt_version = INSIGHTS_PROMPT_VERSION
            insight.generated_at = utc_now()
            insight.error_code = None
            logger.info(
                "insights generated",
                extra={
                    "status": status,
                    "processed_turns": len(labels),
                    "total_turns": len(turns),
                    "model_id": result.model_id,
                    "input_tokens": result.input_tokens,
                    "output_tokens": result.output_tokens,
                },
            )
            return _to_out(meeting_id, insight, show_content=True)

    def _budgeted_lines(
        self, turns: list[tuple[str, int, str, int, str]]
    ) -> tuple[list[str], dict[str, str]]:
        """Contiguous turns from the start until the token budget; never cuts a turn."""
        budget = self.c.settings.insights_token_budget
        lines: list[str] = []
        labels: dict[str, str] = {}
        used = 0
        for turn_id, ordinal, speaker, start_ms, text in turns:
            line = format_turn_line(ordinal, speaker, start_ms, text)
            cost = self.c.count_tokens(line)
            if lines and used + cost > budget:
                break
            lines.append(line)
            labels[turn_label(ordinal)] = turn_id
            used += cost
        return lines, labels

    def _mark_failed(self, meeting_id: str, code: str) -> None:
        with self.c.session_factory.begin() as session:
            insight = session.get(MeetingInsight, meeting_id)
            if insight is not None:
                insight.status, insight.error_code = "failed", code
                insight.content_json, insight.generated_at = None, None

    def _meeting(self, session, meeting_id: str) -> Meeting:  # noqa: ANN001 - SQLAlchemy Session
        meeting = session.get(Meeting, meeting_id)
        if meeting is None:
            raise AppError(ErrorCode.NOT_FOUND, "Meeting not found.", 404)
        if meeting.status == "deleting":
            raise AppError(ErrorCode.INVALID_STATE, "The meeting is being deleted.", 409)
        return meeting


def _validate(raw: str, labels: dict[str, str]) -> ExtractedInsights:
    """Parse model JSON and replace turn labels with real turn IDs; ValueError triggers repair."""
    try:
        extracted = ExtractedInsights.model_validate_json(raw)
    except ValidationError as exc:
        first = exc.errors()[0]
        location = ".".join(str(part) for part in first["loc"])
        raise ValueError(f"invalid insights JSON at '{location}': {first['msg']}") from None

    def resolve(refs: list[str]) -> list[str]:
        unknown = [ref for ref in refs if ref not in labels]
        if unknown:
            raise ValueError(f"unknown turn labels {unknown}; use only labels from the transcript")
        return list(dict.fromkeys(labels[ref] for ref in refs))

    if extracted.summary is not None:
        extracted.summary.turn_ids = resolve(extracted.summary.turn_ids)
    for section in _SECTIONS:
        for item in getattr(extracted, section):
            item.turn_ids = resolve(item.turn_ids)
    return extracted


def _to_out(meeting_id: str, insight: MeetingInsight | None, *, show_content: bool) -> InsightOut:
    if insight is None:
        return InsightOut(
            meeting_id=meeting_id,
            status="pending",
            content=None,
            model_id=None,
            prompt_version=None,
            generated_at=None,
            error_code=None,
        )
    content = None
    if show_content and insight.status in ("ready", "partial") and insight.content_json:
        content = InsightsContent.model_validate_json(insight.content_json)
    return InsightOut(
        meeting_id=meeting_id,
        status=insight.status,  # type: ignore[arg-type]
        content=content,
        model_id=insight.model_id,
        prompt_version=insight.prompt_version,
        generated_at=insight.generated_at,
        error_code=insight.error_code,
    )
