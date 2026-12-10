from pathlib import Path

import httpx
import pytest

from app.core.errors import AppError
from app.providers.transcription import OpenAICompatibleTranscriber

API_KEY = "sk-test-secret"
PROVIDER_BODY_SECRET = "provider-internal-detail"


def make(handler) -> OpenAICompatibleTranscriber:
    return OpenAICompatibleTranscriber(
        base_url="https://stt.test/v1",
        api_key=API_KEY,
        model="whisper-large-v3-turbo",
        timeout_s=5,
        max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def test_verbose_json_segments_map_to_milliseconds(tmp_path: Path) -> None:
    audio = tmp_path / "a.webm"
    audio.write_bytes(b"\x1a\x45\xdf\xa3")
    sent: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent["path"] = request.url.path
        sent["body"] = request.read()
        return httpx.Response(
            200,
            json={
                "task": "transcribe",
                "language": "en",
                "duration": 9.25,
                "text": "Hello. Bye.",
                "segments": [
                    {"id": 0, "start": 0.0, "end": 4.5, "text": " Hello."},
                    {"id": 1, "start": 4.5, "end": 9.25, "text": " Bye."},
                ],
            },
        )

    result = make(handler).transcribe(audio, "audio.webm")
    assert sent["path"] == "/v1/audio/transcriptions"
    assert b"verbose_json" in sent["body"] and b"whisper-large-v3-turbo" in sent["body"]
    assert result.language == "en"
    assert result.duration_ms == 9250
    assert [(s.start_ms, s.end_ms, s.text) for s in result.segments] == [
        (0, 4500, " Hello."),
        (4500, 9250, " Bye."),
    ]


@pytest.mark.parametrize(
    ("status", "code"),
    [(401, "PROVIDER_AUTH_FAILED"), (429, "PROVIDER_RATE_LIMITED"), (500, "PROVIDER_ERROR")],
)
def test_provider_errors_are_mapped_without_leaking(tmp_path: Path, status: int, code: str) -> None:
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"RIFF")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": {"message": PROVIDER_BODY_SECRET}})

    with pytest.raises(AppError) as info:
        make(handler).transcribe(audio, "audio.wav")
    assert info.value.code == code
    assert "transcription provider" in info.value.message
    assert PROVIDER_BODY_SECRET not in info.value.message and API_KEY not in info.value.message


def test_llm_key_is_reused_only_for_the_same_endpoint(tmp_path: Path) -> None:
    from app.core.container import build_transcriber
    from tests.conftest import make_settings

    url = "https://provider.test/v1"
    same = make_settings(
        tmp_path, audio_enabled=True, llm_api_key="k", llm_base_url=url, transcription_base_url=url
    )
    assert build_transcriber(same) is not None
    other = make_settings(
        tmp_path, audio_enabled=True, llm_api_key="k", llm_base_url="https://other.test/v1"
    )
    assert build_transcriber(other) is None
    dedicated = make_settings(
        tmp_path,
        audio_enabled=True,
        llm_base_url="https://other.test/v1",
        transcription_api_key="t",
    )
    assert build_transcriber(dedicated) is not None
    disabled = make_settings(tmp_path, audio_enabled=False, transcription_api_key="t")
    assert build_transcriber(disabled) is None
