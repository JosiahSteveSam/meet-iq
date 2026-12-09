"""Audio extension: transcription draft (no meeting created) and saving a reviewed draft."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.providers.base import TranscriptionResult, TranscriptionSegment
from app.services.audio import audio_tmp_dir
from tests.conftest import make_container, make_settings

WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 64
WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 32


class FakeTranscriber:
    """Test double: returns scripted segments and records what it was given."""

    def __init__(self, segments: list[tuple[float, float, str]] | None = None) -> None:
        self.segments = (
            segments
            if segments is not None
            else [
                (0.0, 4.5, " Let's review the design. "),
                (4.5, 9.0, "AUTH-104 ships Friday."),
            ]
        )
        self.calls: list[tuple[Path, bool]] = []

    def transcribe(self, path: Path, filename: str) -> TranscriptionResult:
        self.calls.append((path, path.exists()))
        return TranscriptionResult(
            language="en",
            duration_ms=9000,
            segments=[
                TranscriptionSegment(int(s * 1000), int(e * 1000), text)
                for s, e, text in self.segments
            ],
        )


@pytest.fixture
def audio_client(tmp_path: Path):
    clients: list[TestClient] = []

    def _make(transcriber: Any = None, **overrides: Any) -> TestClient:
        settings = make_settings(
            tmp_path / f"data{len(clients)}", **{"audio_enabled": True, **overrides}
        )
        container = make_container(settings)
        container.transcriber = transcriber if transcriber is not None else FakeTranscriber()
        client = TestClient(create_app(settings, lambda _s: container))
        client.__enter__()
        clients.append(client)
        return client

    yield _make
    for client in clients:
        client.__exit__(None, None, None)


def _transcribe(client: TestClient, data: bytes = WEBM, name: str = "rec.webm", **form: str):
    fields = {"consent": "true", **form}
    return client.post("/api/v1/audio/transcribe", files={"file": (name, data)}, data=fields)


def _meeting_count(client: TestClient) -> int:
    return client.get("/api/v1/meetings").json()["total"]


def test_transcribe_returns_draft_and_creates_no_meeting(audio_client) -> None:
    transcriber = FakeTranscriber()
    client = audio_client(transcriber)
    response = _transcribe(client)
    assert response.status_code == 200
    body = response.json()
    assert body["language"] == "en"
    assert body["duration_ms"] == 9000
    assert body["turns"] == [
        {"speaker": "Unknown", "start_ms": 0, "end_ms": 4500, "text": "Let's review the design."},
        {"speaker": "Unknown", "start_ms": 4500, "end_ms": 9000, "text": "AUTH-104 ships Friday."},
    ]
    assert _meeting_count(client) == 0
    # The provider saw a real file during the call, and nothing is left afterwards.
    assert transcriber.calls and transcriber.calls[0][1] is True
    assert not transcriber.calls[0][0].exists()


def test_temp_dir_is_empty_after_success_and_failure(audio_client) -> None:
    client = audio_client(FakeTranscriber(segments=[(0, 1, "   ")]))
    response = _transcribe(client, WAV, "clip.wav")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "NO_SPEECH"
    settings = client.app.state.container.settings
    tmp = audio_tmp_dir(settings)
    assert not tmp.exists() or list(tmp.iterdir()) == []


def test_consent_is_required(audio_client) -> None:
    client = audio_client()
    missing = client.post("/api/v1/audio/transcribe", files={"file": ("rec.webm", WEBM)})
    assert missing.status_code == 422
    refused = _transcribe(client, consent="false")
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "VALIDATION_ERROR"


def test_unsupported_media_is_rejected(audio_client) -> None:
    client = audio_client()
    exe = _transcribe(client, b"MZ\x90\x00" + b"\x00" * 64, "setup.exe")
    assert exe.status_code == 415
    assert exe.json()["error"]["code"] == "UNSUPPORTED_MEDIA"
    # Right extension, wrong container bytes.
    fake = _transcribe(client, b"not really audio at all", "rec.webm")
    assert fake.status_code == 415


def test_oversize_audio_is_rejected(audio_client) -> None:
    client = audio_client(audio_max_bytes=1000)
    response = _transcribe(client, WEBM + b"\x00" * 1000)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


def test_default_audio_limit_matches_contract() -> None:
    assert make_settings(Path("unused")).audio_max_bytes == 24_000_000


def test_disabled_audio_returns_feature_disabled(audio_client) -> None:
    client = audio_client(audio_enabled=False)
    response = _transcribe(client)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "FEATURE_DISABLED"
    save = client.post("/api/v1/meetings", json=_draft())
    assert save.status_code == 503
    config = client.get("/api/v1/config").json()
    assert config["features"]["audio"] is False


def test_config_and_health_report_audio_when_enabled(audio_client) -> None:
    client = audio_client()
    config = client.get("/api/v1/config").json()
    assert config["features"]["audio"] is True
    assert config["limits"]["audio_max_bytes"] == 24_000_000
    assert client.get("/api/v1/health").json()["components"]["transcription"] == "configured"


def _draft(**overrides: Any) -> dict[str, Any]:
    return {
        "title": "Design discussion",
        "meeting_date": None,
        "source_type": "recorded",
        "duration_ms": 12000,
        "turns": [
            {
                "speaker": "Unknown",
                "start_ms": 0,
                "end_ms": 4500,
                "text": "Let's review the design.",
            },
            {"speaker": "Ana", "start_ms": 4500, "end_ms": None, "text": "AUTH-104 ships Friday."},
        ],
        **overrides,
    }


def test_saving_draft_creates_searchable_meeting(audio_client) -> None:
    client = audio_client()
    response = client.post("/api/v1/meetings", json=_draft())
    assert response.status_code == 201
    meeting = response.json()
    assert meeting["status"] == "ready"
    assert meeting["source_type"] == "recorded"
    assert meeting["duration_ms"] == 12000
    # Participants come from known speaker labels; the "Unknown" placeholder is not a person.
    assert meeting["participants"] == ["Ana"]
    turns = client.get(f"/api/v1/meetings/{meeting['id']}/transcript").json()["items"]
    assert [(t["ordinal"], t["speaker"], t["end_ms"]) for t in turns] == [
        (0, "Unknown", 4500),
        (1, "Ana", None),
    ]
    container = client.app.state.container
    from app.services.retrieval import RetrievalService

    hits = RetrievalService(container).retrieve("AUTH-104", "AUTH-104", [meeting["id"]])
    assert hits and hits[0].meeting_id == meeting["id"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"turns": []},
        {"source_type": "uploaded"},
        {"title": "   "},
        {
            "turns": [
                {"speaker": "A", "start_ms": 5, "end_ms": None, "text": "x"},
                {"speaker": "A", "start_ms": 1, "end_ms": None, "text": "y"},
            ]
        },
        {"turns": [{"speaker": "A", "start_ms": 5, "end_ms": 2, "text": "x"}]},
        {"turns": [{"speaker": "A", "start_ms": 0, "end_ms": None, "text": "   "}]},
        {"duration_ms": 1000},
    ],
)
def test_invalid_drafts_are_rejected_without_a_record(audio_client, overrides) -> None:
    client = audio_client()
    response = client.post("/api/v1/meetings", json=_draft(**overrides))
    assert response.status_code == 422
    assert _meeting_count(client) == 0
