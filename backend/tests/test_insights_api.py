import json
import re

from sqlalchemy import select

from app.models.tables import Meeting, MeetingInsight, TranscriptTurn
from app.services.recovery import recover_interrupted
from tests.fakes import FakeLLM
from tests.test_meetings_api import upload

API = "/api/v1"
TRANSCRIPT = (
    b"[00:00:05] Sarah: Let's prioritize authentication for this sprint.\n"
    b"[00:00:20] Maya: I propose magic links instead of passwords.\n"
    b"[00:00:40] Alex: Someone should update the deployment runbook.\n"
    b"[00:01:00] Dev: Are we doing load testing before launch?\n"
)
_TLABEL = re.compile(r"\[(T\d+)\]")


def insights_reply(messages: list[dict[str, str]]) -> str:
    labels = _TLABEL.findall(messages[-1]["content"])
    first, last = labels[0], labels[-1]
    return json.dumps(
        {
            "summary": {"text": "Authentication was prioritized.", "turn_ids": [first]},
            "topics": [{"label": "Authentication", "turn_ids": [first]}],
            "decisions": [
                {"text": "Prioritize authentication", "status": "agreed", "turn_ids": [first]},
                {"text": "Use magic links", "status": "proposed", "turn_ids": [labels[1]]},
            ],
            "action_items": [
                {
                    "task": "Update the deployment runbook",
                    "owner": None,
                    "due_date": None,
                    "due_text": None,
                    "turn_ids": [labels[min(2, len(labels) - 1)]],
                }
            ],
            "blockers": [],
            "open_questions": [{"text": "Is load testing planned?", "turn_ids": [last]}],
        }
    )


def add_meeting(client) -> str:
    return upload(client, ("sync.txt", TRANSCRIPT, "text/plain")).json()["items"][0]["meeting_id"]


def test_pending_by_default(client):
    mid = add_meeting(client)
    body = client.get(f"{API}/meetings/{mid}/insights").json()
    assert body == {
        "meeting_id": mid,
        "status": "pending",
        "content": None,
        "model_id": None,
        "prompt_version": None,
        "generated_at": None,
        "error_code": None,
    }


def test_generate_maps_labels_to_turn_ids(client, container, fake_llm):  # AC-04
    mid = add_meeting(client)
    fake_llm.script = [insights_reply]
    res = client.post(f"{API}/meetings/{mid}/insights/generate")
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["status"], body["model_id"], body["prompt_version"]) == (
        "ready",
        "fake-model",
        "insights-v1",
    )
    assert body["generated_at"] is not None
    content = body["content"]
    assert content["coverage"] == {"processed_turns": 4, "total_turns": 4}
    assert content["action_items"][0]["owner"] is None
    assert [d["status"] for d in content["decisions"]] == ["agreed", "proposed"]
    with container.session_factory() as session:
        turn_ids = set(
            session.scalars(select(TranscriptTurn.id).where(TranscriptTurn.meeting_id == mid))
        )
    cited = {
        tid
        for section in ("topics", "decisions", "action_items", "blockers", "open_questions")
        for item in content[section]
        for tid in item["turn_ids"]
    } | set(content["summary"]["turn_ids"])
    assert cited and cited <= turn_ids
    assert client.get(f"{API}/meetings/{mid}/insights").json() == body
    assert client.get(f"{API}/meetings/{mid}").json()["insights_status"] == "ready"


def test_partial_when_over_budget(make_client):
    llm = FakeLLM([insights_reply])
    client = make_client(llm=llm, insights_token_budget=20)
    mid = add_meeting(client)
    body = client.post(f"{API}/meetings/{mid}/insights/generate").json()
    assert body["status"] == "partial"
    coverage = body["content"]["coverage"]
    assert 0 < coverage["processed_turns"] < coverage["total_turns"] == 4
    assert "load testing" not in llm.calls[0][-1]["content"]


def test_invalid_labels_fail_after_repair(client, fake_llm):
    mid = add_meeting(client)
    bad = json.dumps(
        {
            "summary": {"text": "x", "turn_ids": ["T99"]},
            "topics": [],
            "decisions": [],
            "action_items": [],
            "blockers": [],
            "open_questions": [],
        }
    )
    fake_llm.script = [bad, "not json"]
    res = client.post(f"{API}/meetings/{mid}/insights/generate")
    assert res.status_code == 502 and res.json()["error"]["code"] == "INVALID_MODEL_OUTPUT"
    assert len(fake_llm.calls) == 2
    body = client.get(f"{API}/meetings/{mid}/insights").json()
    assert (body["status"], body["error_code"], body["content"]) == (
        "failed",
        "INVALID_MODEL_OUTPUT",
        None,
    )


def test_not_ready_meeting_409(client, container, fake_llm):
    mid = add_meeting(client)
    with container.session_factory.begin() as session:
        session.get(Meeting, mid).status = "failed"
    res = client.post(f"{API}/meetings/{mid}/insights/generate")
    assert res.status_code == 409 and res.json()["error"]["code"] == "INVALID_STATE"
    assert client.get(f"{API}/meetings/{mid}/insights").json()["content"] is None
    assert fake_llm.calls == []


def test_missing_llm_and_unknown_meeting(make_client):
    client = make_client(llm=None)
    mid = add_meeting(client)
    res = client.post(f"{API}/meetings/{mid}/insights/generate")
    assert res.status_code == 503 and res.json()["error"]["code"] == "PROVIDER_NOT_CONFIGURED"
    assert client.get(f"{API}/meetings/{mid}/insights").json()["status"] == "pending"
    assert (
        client.get(f"{API}/meetings/00000000-0000-4000-8000-000000000000/insights").status_code
        == 404
    )


def test_concurrent_generation_conflicts(client, container, fake_llm):
    mid = add_meeting(client)
    with container.session_factory.begin() as session:
        session.get(MeetingInsight, mid).status = "generating"
    res = client.post(f"{API}/meetings/{mid}/insights/generate")
    assert res.status_code == 409 and res.json()["error"]["code"] == "RESOURCE_BUSY"


def test_startup_recovery_marks_interrupted_work_failed(client, container):
    mid = add_meeting(client)
    with container.session_factory.begin() as session:
        session.get(Meeting, mid).status = "indexing"
        session.get(MeetingInsight, mid).status = "generating"
    recover_interrupted(container)
    with container.session_factory() as session:
        meeting, insight = session.get(Meeting, mid), session.get(MeetingInsight, mid)
        assert (meeting.status, meeting.error_code) == ("failed", "INDEX_FAILED")
        assert insight.status == "failed"
    assert client.post(f"{API}/meetings/{mid}/retry").status_code == 200
