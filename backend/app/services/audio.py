"""Audio extension: validate an upload, transcribe it into a reviewable draft, delete the audio."""

import logging
import tempfile
from pathlib import Path

from app.core.container import Container
from app.core.errors import AppError, ErrorCode
from app.core.settings import Settings
from app.schemas.audio import DraftTurn, TranscriptDraft

logger = logging.getLogger("meetiq.audio")

UNKNOWN_SPEAKER = "Unknown"


def _is_webm(head: bytes) -> bool:
    return head.startswith(b"\x1a\x45\xdf\xa3")


def _is_wav(head: bytes) -> bool:
    return head[:4] == b"RIFF" and head[8:12] == b"WAVE"


def _is_mp3(head: bytes) -> bool:
    return head.startswith(b"ID3") or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0)


def _is_mp4(head: bytes) -> bool:
    return head[4:8] == b"ftyp"


# Extension → container check: both must agree before anything reaches the provider.
_CONTAINERS = {
    ".webm": _is_webm,
    ".wav": _is_wav,
    ".mp3": _is_mp3,
    ".mp4": _is_mp4,
    ".m4a": _is_mp4,
}


def audio_tmp_dir(settings: Settings) -> Path:
    return settings.data_dir / "tmp" / "audio"


def require_audio(container: Container) -> None:
    if not container.settings.audio_enabled:
        raise AppError(ErrorCode.FEATURE_DISABLED, "Audio transcription is not enabled.", 503)


class AudioService:
    def __init__(self, container: Container) -> None:
        self.c = container

    def transcribe(self, filename: str, data: bytes) -> TranscriptDraft:
        require_audio(self.c)
        if self.c.transcriber is None:
            raise AppError(
                ErrorCode.PROVIDER_NOT_CONFIGURED,
                "No transcription provider is configured on the server.",
                503,
            )
        settings = self.c.settings
        if len(data) > settings.audio_max_bytes:
            raise AppError(
                ErrorCode.PAYLOAD_TOO_LARGE,
                "The audio file is too large.",
                413,
                details={"max_bytes": settings.audio_max_bytes},
            )
        suffix = Path(filename).suffix.lower()
        check = _CONTAINERS.get(suffix)
        if check is None or not check(data[:16]):
            raise AppError(
                ErrorCode.UNSUPPORTED_MEDIA,
                "Use a WebM, MP4/M4A, WAV or MP3 audio file.",
                415,
            )

        tmp_dir = audio_tmp_dir(settings)
        tmp_dir.mkdir(parents=True, exist_ok=True)
        # Server-controlled name; the client filename only contributes a vetted suffix.
        with tempfile.NamedTemporaryFile(dir=tmp_dir, suffix=suffix, delete=False) as handle:
            path = Path(handle.name)
            handle.write(data)
        try:
            result = self.c.transcriber.transcribe(path, f"audio{suffix}")
        finally:
            path.unlink(missing_ok=True)

        turns = [
            DraftTurn(
                speaker=UNKNOWN_SPEAKER,
                start_ms=s.start_ms,
                end_ms=max(s.start_ms, s.end_ms),
                text=s.text,
            )
            for s in sorted(result.segments, key=lambda s: s.start_ms)
            if s.text.strip()
        ]
        if not turns:
            raise AppError(ErrorCode.NO_SPEECH, "No speech was recognized in the recording.", 422)
        duration = result.duration_ms
        if duration is not None:
            # Provider durations can round below the last segment end; keep the draft saveable.
            duration = max(duration, max(t.end_ms or t.start_ms for t in turns))
        return TranscriptDraft(language=result.language, duration_ms=duration, turns=turns)
