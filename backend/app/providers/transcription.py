"""OpenAI-compatible speech-to-text adapter (OpenAI whisper-1 by default). Only SDK touchpoint."""

from pathlib import Path
from typing import Any

import httpx
import openai

from app.providers.base import TranscriptionResult, TranscriptionSegment
from app.providers.llm import map_provider_error


class OpenAICompatibleTranscriber:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout_s: float,
        *,
        max_retries: int = 1,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.model_id = model
        self._client = openai.OpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=timeout_s,
            max_retries=max_retries,
            http_client=http_client,
        )

    def transcribe(self, path: Path, filename: str) -> TranscriptionResult:
        try:
            with path.open("rb") as audio:
                response = self._client.audio.transcriptions.create(
                    model=self.model_id,
                    file=(filename, audio),
                    response_format="verbose_json",
                    timestamp_granularities=["segment"],
                )
        except openai.APIError as exc:
            raise map_provider_error(exc, "transcription provider") from None
        segments = [
            TranscriptionSegment(
                start_ms=_ms(_field(s, "start")) or 0,
                end_ms=_ms(_field(s, "end")) or 0,
                text=str(_field(s, "text") or ""),
            )
            for s in (_field(response, "segments") or [])
        ]
        return TranscriptionResult(
            language=_field(response, "language"),
            duration_ms=_ms(_field(response, "duration")),
            segments=segments,
        )


def _field(obj: Any, name: str) -> Any:
    # Provider extensions may arrive as dicts rather than typed SDK attributes.
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


def _ms(seconds: Any) -> int | None:
    return round(float(seconds) * 1000) if seconds is not None else None
