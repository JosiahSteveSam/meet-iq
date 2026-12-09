"""Conversation resources (API Contract §7)."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, model_validator

DEFAULT_SESSION_TITLE = "New conversation"


class ScopeIn(BaseModel):
    type: Literal["all", "selected"]
    meeting_ids: list[UUID] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check(self) -> "ScopeIn":
        if self.type == "all" and self.meeting_ids:
            raise ValueError("scope 'all' requires an empty meeting_ids list")
        if self.type == "selected":
            if not self.meeting_ids:
                raise ValueError("scope 'selected' requires at least one meeting ID")
            if len(set(self.meeting_ids)) != len(self.meeting_ids):
                raise ValueError("meeting_ids must be distinct")
        return self


class SessionCreate(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None
    scope: ScopeIn


class ScopeOut(BaseModel):
    type: Literal["all", "selected"]
    meeting_ids: list[str]


class SessionOut(BaseModel):
    id: str
    title: str
    scope: ScopeOut
    available_meeting_ids: list[str]
    created_at: str
    updated_at: str


class MessageCreate(BaseModel):
    client_message_id: UUID
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class CitationOut(BaseModel):
    number: int
    meeting_id: str
    meeting_title: str
    meeting_date: str | None
    turn_id: str
    speaker: str
    start_ms: int
    end_ms: int | None
    char_start: int
    char_end: int
    excerpt: str


class SelectedChunkOut(BaseModel):
    chunk_id: str
    meeting_id: str
    dense_rank: int | None
    sparse_rank: int | None
    fused_score: float | None


class UsageOut(BaseModel):
    input_tokens: int | None
    output_tokens: int | None


class DiagnosticsOut(BaseModel):
    request_id: str
    retrieval_mode: str
    model_id: str | None
    stage_ms: dict[str, float]
    candidate_counts: dict[str, int]
    selected_chunks: list[SelectedChunkOut]
    usage: UsageOut | None


class MessageOut(BaseModel):
    id: str
    session_id: str
    ordinal: int
    role: Literal["user", "assistant"]
    content: str
    status: Literal["processing", "ready", "failed", "redacted"]
    client_message_id: str | None
    reply_to_id: str | None
    answer_status: Literal["answered", "partial", "insufficient_evidence"] | None
    model_id: str | None
    error_code: str | None
    citations: list[CitationOut]
    diagnostics: DiagnosticsOut | None
    created_at: str
    updated_at: str


class ExchangeOut(BaseModel):
    user: MessageOut
    assistant: MessageOut
