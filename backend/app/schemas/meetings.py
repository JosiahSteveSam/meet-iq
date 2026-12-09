from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import ErrorBody

SourceType = Literal["uploaded", "recorded", "audio_upload", "demo"]
MeetingStatus = Literal["indexing", "ready", "failed", "deleting"]
InsightStatus = Literal["pending", "generating", "ready", "partial", "failed"]


class MeetingOut(BaseModel):
    """API Contract §4.1 Meeting resource."""

    id: str
    title: str
    meeting_date: str | None
    source_type: SourceType
    source_filename: str | None
    duration_ms: int | None
    participants: list[str]
    turn_count: int
    status: MeetingStatus
    insights_status: InsightStatus
    error_code: str | None
    created_at: str
    updated_at: str


class LifecycleOut(BaseModel):
    """Meeting pending deletion: metadata and content are hidden."""

    id: str
    status: Literal["deleting"]
    error_code: str | None
    updated_at: str


class UploadMetadata(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    meeting_date: date | None = None

    @field_validator("title")
    @classmethod
    def _trim(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("title must not be blank")
        return value


class UploadOutcome(BaseModel):
    filename: str
    outcome: Literal["ready", "failed", "rejected"]
    meeting_id: str | None
    error: ErrorBody | None


class UploadResult(BaseModel):
    items: list[UploadOutcome]


class DemoOutcome(BaseModel):
    demo_key: str
    outcome: Literal["created", "existing", "failed"]
    meeting_id: str | None
    error: ErrorBody | None


class DemoResult(BaseModel):
    items: list[DemoOutcome]


class TurnOut(BaseModel):
    id: str
    ordinal: int
    speaker: str
    start_ms: int
    end_ms: int | None
    text: str
