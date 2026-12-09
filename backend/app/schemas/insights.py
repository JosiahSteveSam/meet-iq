"""Meeting insights (Backend Schema §3.5, API Contract §5)."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
TurnRefs = Annotated[list[str], Field(min_length=1)]
DecisionStatus = Literal["agreed", "proposed", "reversed", "unclear"]


class SummaryItem(BaseModel):
    text: NonBlank
    turn_ids: TurnRefs


class TopicItem(BaseModel):
    label: NonBlank
    turn_ids: TurnRefs


class DecisionItem(BaseModel):
    text: NonBlank
    status: DecisionStatus
    turn_ids: TurnRefs


class ActionItem(BaseModel):
    task: NonBlank
    owner: str | None = None
    due_date: date | None = None
    due_text: str | None = None
    turn_ids: TurnRefs


class TextItem(BaseModel):
    text: NonBlank
    turn_ids: TurnRefs


class Coverage(BaseModel):
    processed_turns: int
    total_turns: int


class ExtractedInsights(BaseModel):
    """What the model returns: every item points at processed transcript turns."""

    summary: SummaryItem | None
    topics: list[TopicItem]
    decisions: list[DecisionItem]
    action_items: list[ActionItem]
    blockers: list[TextItem]
    open_questions: list[TextItem]


class InsightsContent(ExtractedInsights):
    coverage: Coverage


class InsightOut(BaseModel):
    meeting_id: str
    status: Literal["pending", "generating", "ready", "partial", "failed"]
    content: InsightsContent | None
    model_id: str | None
    prompt_version: str | None
    generated_at: str | None
    error_code: str | None
