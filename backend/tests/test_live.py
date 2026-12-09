"""Opt-in end-to-end check against the real models and LLM. Run: uv run pytest -m live -v"""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.settings import Settings
from app.main import create_app

pytestmark = pytest.mark.live


def test_release_date_change_is_answered_across_meetings(tmp_path):
    settings = Settings(data_dir=tmp_path / "data")  # reads LLM_API_KEY from the repo .env
    if not settings.llm_configured:
        pytest.skip("LLM_API_KEY is not configured")
    with TestClient(create_app(settings)) as client:
        demo = client.post("/api/v1/meetings/demo").json()["items"]
        assert all(item["outcome"] == "created" for item in demo)
        session = client.post(
            "/api/v1/chat/sessions", json={"scope": {"type": "all", "meeting_ids": []}}
        ).json()
        res = client.post(
            f"/api/v1/chat/sessions/{session['id']}/messages",
            json={"client_message_id": str(uuid4()), "content": "How did the release date change?"},
        )
        assert res.status_code == 200, res.text
        assistant = res.json()["assistant"]
        assert assistant["answer_status"] == "answered"
        assert len(assistant["citations"]) >= 2
        assert len({c["meeting_id"] for c in assistant["citations"]}) >= 2
        print("\nANSWER:", assistant["content"])
        for c in assistant["citations"]:
            print(f"[{c['number']}] {c['meeting_title']} {c['speaker']}: {c['excerpt']}")
