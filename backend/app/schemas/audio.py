from datetime import date
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Speaker = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class DraftTurn(BaseModel):
    speaker: Speaker
    start_ms: int = Field(ge=0)
    end_ms: int | None = Field(default=None, ge=0)
    text: str

    @field_validator("text")
    @classmethod
    def _normalize_text(cls, value: str) -> str:
        # One turn is one line in the canonical transcript, so collapse internal whitespace.
        text = " ".join(value.split())
        if not text:
            raise ValueError("text must not be blank")
        return text

    @model_validator(mode="after")
    def _end_after_start(self) -> Self:
        if self.end_ms is not None and self.end_ms < self.start_ms:
            raise ValueError("end_ms must not precede start_ms")
        return self


class TranscriptDraft(BaseModel):
    """Result of POST /audio/transcribe: reviewed by the user, never stored by the server."""

    language: str | None
    duration_ms: int | None
    turns: list[DraftTurn]


class DraftMeetingIn(BaseModel):
    title: Title
    meeting_date: date | None = None
    source_type: Literal["recorded", "audio_upload"]
    duration_ms: int | None = Field(default=None, ge=0)
    turns: list[DraftTurn] = Field(min_length=1, max_length=5000)

    @model_validator(mode="after")
    def _ordered_and_covered(self) -> Self:
        starts = [t.start_ms for t in self.turns]
        if starts != sorted(starts):
            raise ValueError("turns must be ordered by non-decreasing start_ms")
        if self.duration_ms is not None:
            last = max(max(t.start_ms, t.end_ms or 0) for t in self.turns)
            if last > self.duration_ms:
                raise ValueError("duration_ms must cover every turn offset")
        return self
