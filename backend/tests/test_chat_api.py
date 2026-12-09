from uuid import uuid4

from app.models.tables import Meeting, TranscriptTurn
from app.services.chat import session_lock
from tests.fakes import FakeLLM, auto_reply
from tests.test_meetings_api import SPRINT, upload

PAYMENTS = (
    b"[00:00:05] Sarah: Payment integration PAY-201 moves to next sprint.\n"
    b"[00:00:20] Alex: Then billing stays manual for now.\n"
)
API = "/api/v1"


def add_meetings(client) -> tuple[str, str]:
    items = upload(
        client,
        ("sprint.txt", SPRINT, "text/plain"),
        ("payments.txt", PAYMENTS, "text/plain"),
        metadata=[{"title": "Sprint Planning"}, {"title": "Payments Sync"}],
    ).json()["items"]
    return items[0]["meeting_id"], items[1]["meeting_id"]


def new_session(client, scope_type="all", meeting_ids=()):
    res = client.post(
        f"{API}/chat/sessions",
        json={"scope": {"type": scope_type, "meeting_ids": list(meeting_ids)}},
    )
    assert res.status_code == 201, res.text
    return res.json()


def ask(client, session_id, content, client_id=None):
    return client.post(
        f"{API}/chat/sessions/{session_id}/messages",
        json={"client_message_id": client_id or str(uuid4()), "content": content},
    )


def test_session_resource_shape(client):
    m1, m2 = add_meetings(client)
    s = new_session(client, "selected", [m1])
    assert s["title"] == "New conversation"
    assert s["scope"] == {"type": "selected", "meeting_ids": [m1]}
    assert s["available_meeting_ids"] == [m1]
    all_scope = new_session(client)
    assert set(all_scope["available_meeting_ids"]) == {m1, m2}
    assert client.get(f"{API}/chat/sessions/{s['id']}").json()["id"] == s["id"]
    listed = client.get(f"{API}/chat/sessions").json()
    assert listed["total"] == 2


def test_session_scope_validation(client):
    m1, _ = add_meetings(client)
    post = lambda body: client.post(f"{API}/chat/sessions", json=body)  # noqa: E731
    assert post({"scope": {"type": "all", "meeting_ids": [m1]}}).status_code == 422
    assert post({"scope": {"type": "selected", "meeting_ids": []}}).status_code == 422
    assert post({"scope": {"type": "selected", "meeting_ids": [m1, m1]}}).status_code == 422
    missing = post({"scope": {"type": "selected", "meeting_ids": [str(uuid4())]}})
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "NOT_FOUND"
    assert client.get(f"{API}/chat/sessions/{uuid4()}").status_code == 404


def test_answer_with_verified_citation(client, container, fake_llm):  # AC-08
    m1, _ = add_meetings(client)
    s = new_session(client, "selected", [m1])
    res = ask(client, s["id"], "What was prioritized this sprint?")
    assert res.status_code == 200, res.text
    body = res.json()
    user, assistant = body["user"], body["assistant"]
    assert (user["role"], user["ordinal"], assistant["ordinal"]) == ("user", 0, 1)
    assert assistant["reply_to_id"] == user["id"]
    assert (assistant["status"], assistant["answer_status"]) == ("ready", "answered")
    assert assistant["model_id"] == "fake-model" and assistant["diagnostics"] is None
    cite = assistant["citations"][0]
    assert cite["number"] == 1 and cite["meeting_title"] == "Sprint Planning"
    with container.session_factory() as session:
        turn = session.get(TranscriptTurn, cite["turn_id"])
    assert cite["excerpt"] == turn.text[cite["char_start"] : cite["char_end"]]
    assert (cite["speaker"], cite["start_ms"]) == (turn.speaker, turn.start_ms)
    assert client.get(f"{API}/chat/sessions/{s['id']}").json()["title"].startswith("What was")
    history = client.get(f"{API}/chat/sessions/{s['id']}/messages").json()
    assert [m["role"] for m in history["items"]] == ["user", "assistant"]


def test_replay_same_client_id_no_model_call(client, fake_llm):
    add_meetings(client)
    s = new_session(client)
    cid = str(uuid4())
    first = ask(client, s["id"], "What was prioritized?", cid).json()
    calls = len(fake_llm.calls)
    again = ask(client, s["id"], "  What was prioritized?  ", cid)
    assert again.status_code == 200
    assert again.json()["assistant"]["id"] == first["assistant"]["id"]
    assert len(fake_llm.calls) == calls


def test_same_id_different_content_conflicts(client, fake_llm):
    add_meetings(client)
    s = new_session(client)
    cid = str(uuid4())
    ask(client, s["id"], "What was prioritized?", cid)
    res = ask(client, s["id"], "Something else?", cid)
    assert res.status_code == 409 and res.json()["error"]["code"] == "MESSAGE_ID_CONFLICT"


def test_no_ready_meetings_abstains_without_llm(client, fake_llm):
    s = new_session(client)
    body = ask(client, s["id"], "What was decided?").json()["assistant"]
    assert body["answer_status"] == "insufficient_evidence"
    assert body["model_id"] is None and body["citations"] == []
    assert fake_llm.calls == []


def test_selected_scope_never_leaks(client, fake_llm):  # AC-05
    m1, _ = add_meetings(client)
    s = new_session(client, "selected", [m1])
    ask(client, s["id"], "payment billing PAY-201 authentication")
    prompt = fake_llm.calls[-1][-1]["content"]
    assert 'meeting="Sprint Planning"' in prompt
    assert 'meeting="Payments Sync"' not in prompt and "PAY-201 moves" not in prompt


def test_follow_up_uses_rewrite(client, container, fake_llm):  # AC-07
    add_meetings(client)
    s = new_session(client)
    ask(client, s["id"], "Who will complete the authentication API?")
    queries: list[str] = []
    original = container.dense.embed_query
    container.dense.embed_query = lambda text: (queries.append(text), original(text))[1]
    before = len(fake_llm.calls)
    res = ask(client, s["id"], "When is it due?")
    assert res.status_code == 200
    rewrite_call, answer_call = fake_llm.calls[before:]
    assert "standalone_question" in rewrite_call[0]["content"]
    assert "Who will complete the authentication API?" in rewrite_call[-1]["content"]
    assert queries == ["standalone When is it due?"]
    assert "Question: When is it due?" in answer_call[-1]["content"]


def test_rewrite_failure_falls_back_to_original(client, container, fake_llm):
    add_meetings(client)
    s = new_session(client)
    ask(client, s["id"], "Who will complete the authentication API?")
    fake_llm.script = ["not json", auto_reply]
    queries: list[str] = []
    original = container.dense.embed_query
    container.dense.embed_query = lambda text: (queries.append(text), original(text))[1]
    assert ask(client, s["id"], "When is it due?").status_code == 200
    assert queries == ["When is it due?"]


def test_invalid_model_output_saves_nothing(client, fake_llm):
    add_meetings(client)
    s = new_session(client)
    fake_llm.script = ["bad", "bad"]
    res = ask(client, s["id"], "What was prioritized?")
    assert res.status_code == 502 and res.json()["error"]["code"] == "INVALID_MODEL_OUTPUT"
    assert client.get(f"{API}/chat/sessions/{s['id']}/messages").json()["items"] == []


def test_missing_llm_only_blocks_ai(make_client):  # Review Focus 3 / AC-12
    client = make_client(llm=None)
    m1, _ = add_meetings(client)
    assert client.get(f"{API}/meetings/{m1}/transcript").status_code == 200
    s = new_session(client)
    res = ask(client, s["id"], "What was prioritized?")
    assert res.status_code == 503 and res.json()["error"]["code"] == "PROVIDER_NOT_CONFIGURED"


def test_deleted_meeting_redacts_and_scope_abstains(client, fake_llm):  # RF 4 / AC-10
    m1, _ = add_meetings(client)
    s = new_session(client, "selected", [m1])
    ask(client, s["id"], "What was prioritized?")
    assert client.delete(f"{API}/meetings/{m1}").status_code == 204
    old = client.get(f"{API}/chat/sessions/{s['id']}/messages").json()["items"]
    assert old[0]["content"] == "What was prioritized?"
    assert (old[1]["status"], old[1]["citations"], old[1]["answer_status"]) == (
        "redacted",
        [],
        None,
    )
    again = ask(client, s["id"], "What was prioritized?")
    assert again.status_code == 200
    assert again.json()["assistant"]["answer_status"] == "insufficient_evidence"
    assert client.get(f"{API}/chat/sessions/{s['id']}").json()["available_meeting_ids"] == []


def test_pending_deletion_is_masked_on_read(client, container, fake_llm):
    m1, _ = add_meetings(client)
    s = new_session(client, "selected", [m1])
    ask(client, s["id"], "What was prioritized?")
    with container.session_factory.begin() as session:
        session.get(Meeting, m1).status = "deleting"
    items = client.get(f"{API}/chat/sessions/{s['id']}/messages").json()["items"]
    assert items[1]["status"] == "redacted" and items[1]["citations"] == []
    assert "Authentication" not in items[1]["content"]


def test_concurrent_generation_is_busy(client, fake_llm):
    add_meetings(client)
    s = new_session(client)
    with session_lock(s["id"]):
        res = ask(client, s["id"], "What was prioritized?")
        assert res.status_code == 409 and res.json()["error"]["code"] == "RESOURCE_BUSY"
        assert client.delete(f"{API}/chat/sessions/{s['id']}").status_code == 409


def test_session_delete_keeps_meetings(client, fake_llm):
    add_meetings(client)
    s = new_session(client)
    ask(client, s["id"], "What was prioritized?")
    assert client.delete(f"{API}/chat/sessions/{s['id']}").status_code == 204
    assert client.delete(f"{API}/chat/sessions/{s['id']}").status_code == 204
    assert client.get(f"{API}/chat/sessions/{s['id']}").status_code == 404
    assert client.get(f"{API}/meetings").json()["total"] == 2


def test_diagnostics_only_when_enabled(make_client):
    client = make_client(llm=FakeLLM([auto_reply] * 5), debug_retrieval=True)
    add_meetings(client)
    s = new_session(client)
    diag = ask(client, s["id"], "What was prioritized?").json()["assistant"]["diagnostics"]
    assert diag["retrieval_mode"] == "hybrid" and diag["model_id"] == "fake-model"
    assert {"retrieve", "generate"} <= set(diag["stage_ms"])
    assert diag["selected_chunks"] and diag["usage"] == {"input_tokens": 10, "output_tokens": 5}
    assert "prioritized" not in str(diag)


def test_question_validation(client, fake_llm):
    s = new_session(client)
    assert ask(client, s["id"], "   ").status_code == 422
    assert ask(client, s["id"], "x" * 2001).status_code == 422
    bad_id = client.post(
        f"{API}/chat/sessions/{s['id']}/messages",
        json={"client_message_id": "not-a-uuid", "content": "Hi?"},
    )
    assert bad_id.status_code == 422
    assert ask(client, str(uuid4()), "Hi?").status_code == 404


def test_session_deleted_while_waiting_for_lock_makes_no_model_call(
    client, container, fake_llm, monkeypatch
):  # review finding 8
    from contextlib import contextmanager

    import app.services.chat as chat_module
    from app.models.tables import ChatSession

    add_meetings(client)
    s = new_session(client)
    real_lock = chat_module.session_lock

    @contextmanager
    def lock_then_delete(session_id):
        with real_lock(session_id):
            with container.session_factory.begin() as session:
                session.execute(ChatSession.__table__.delete().where(ChatSession.id == session_id))
            yield

    monkeypatch.setattr(chat_module, "session_lock", lock_then_delete)
    res = ask(client, s["id"], "What was prioritized?")
    assert res.status_code == 404
    assert fake_llm.calls == []
