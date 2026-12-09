import json

from sqlalchemy import func, select

from app.models.tables import Chunk

SPRINT = (
    b"[00:00:12] Sarah: Let's prioritize authentication for this sprint.\n"
    b"[00:00:28] Alex: I can complete the authentication API by Friday.\n"
)


def upload(client, *files, metadata=None):
    data = {"metadata": json.dumps(metadata)} if metadata is not None else None
    return client.post(
        "/api/v1/meetings/upload",
        files=[("files", (name, body, mime)) for name, body, mime in files],
        data=data,
    )


def test_mixed_batch(client):  # AC-01
    r = upload(client, ("sprint.txt", SPRINT, "text/plain"), ("bad.txt", b"hello", "text/plain"))
    assert r.status_code == 200
    a, b = r.json()["items"]
    assert a["outcome"] == "ready" and a["meeting_id"] and a["error"] is None
    assert b["outcome"] == "rejected" and b["meeting_id"] is None
    assert b["error"]["code"] == "INVALID_TRANSCRIPT"
    assert b["error"]["details"] == {"line": 1}
    assert client.get("/api/v1/meetings").json()["total"] == 1


def test_filename_sanitized_and_non_txt_rejected(client):  # Review Focus 2
    items = upload(
        client,
        ("../../x/notes.txt", SPRINT, "text/plain"),
        ("deck.pdf", SPRINT, "application/pdf"),
    ).json()["items"]
    m = client.get(f"/api/v1/meetings/{items[0]['meeting_id']}").json()
    assert m["source_filename"] == "notes.txt"
    assert m["title"] == "notes"
    assert items[1]["outcome"] == "rejected"
    assert items[1]["error"]["code"] == "UNSUPPORTED_MEDIA"


def test_metadata_sets_title_and_date(client):
    items = upload(
        client,
        ("a.txt", SPRINT, "text/plain"),
        metadata=[{"title": "  Sprint Planning ", "meeting_date": "2026-12-01"}],
    ).json()["items"]
    m = client.get(f"/api/v1/meetings/{items[0]['meeting_id']}").json()
    assert (m["title"], m["meeting_date"]) == ("Sprint Planning", "2026-12-01")


def test_metadata_length_mismatch_is_422(client):
    r = upload(client, ("a.txt", SPRINT, "text/plain"), metadata=[{}, {}])
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_too_many_files_is_422(client):
    r = upload(client, *[(f"{i}.txt", SPRINT, "text/plain") for i in range(6)])
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_oversize_file_rejected_per_file(client):
    big = SPRINT + b"x" * 2_097_153
    items = upload(client, ("big.txt", big, "text/plain")).json()["items"]
    assert items[0]["outcome"] == "rejected"
    assert items[0]["error"]["code"] == "PAYLOAD_TOO_LARGE"


def test_meeting_resource_shape(client):
    mid = upload(client, ("sprint.txt", SPRINT, "text/plain")).json()["items"][0]["meeting_id"]
    m = client.get(f"/api/v1/meetings/{mid}").json()
    assert m["participants"] == ["Sarah", "Alex"]
    assert m["turn_count"] == 2
    assert m["status"] == "ready"
    assert m["insights_status"] == "pending"
    assert m["meeting_date"] is None
    assert m["source_type"] == "uploaded"
    assert m["duration_ms"] is None


def test_list_search_and_pagination(client):
    upload(client, ("alpha.txt", SPRINT, "text/plain"), ("beta.txt", SPRINT, "text/plain"))
    assert [m["title"] for m in client.get("/api/v1/meetings?q=ALP").json()["items"]] == ["alpha"]
    page = client.get("/api/v1/meetings?limit=1&offset=1").json()
    assert (page["total"], page["limit"], page["offset"], len(page["items"])) == (2, 1, 1, 1)


def test_transcript_returns_turns_in_order(client):
    mid = upload(client, ("sprint.txt", SPRINT, "text/plain")).json()["items"][0]["meeting_id"]
    body = client.get(f"/api/v1/meetings/{mid}/transcript").json()
    assert body["total"] == 2
    first = body["items"][0]
    assert (first["ordinal"], first["speaker"], first["start_ms"], first["end_ms"]) == (
        0,
        "Sarah",
        12000,
        None,
    )


def test_unknown_meeting_is_404(client):
    r = client.get("/api/v1/meetings/00000000-0000-4000-8000-000000000000")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "NOT_FOUND"


def test_index_failure_then_retry(client, container, monkeypatch):
    original = container.vector_store.upsert

    def broken(points):
        raise RuntimeError("qdrant down")

    monkeypatch.setattr(container.vector_store, "upsert", broken)
    item = upload(client, ("sprint.txt", SPRINT, "text/plain")).json()["items"][0]
    assert item["outcome"] == "failed"
    assert item["error"]["code"] == "INDEX_FAILED"
    mid = item["meeting_id"]
    m = client.get(f"/api/v1/meetings/{mid}").json()
    assert (m["status"], m["error_code"]) == ("failed", "INDEX_FAILED")
    assert client.get(f"/api/v1/meetings/{mid}/transcript").status_code == 200

    monkeypatch.setattr(container.vector_store, "upsert", original)
    retried = client.post(f"/api/v1/meetings/{mid}/retry").json()
    assert (retried["id"], retried["status"], retried["error_code"]) == (mid, "ready", None)
    assert container.vector_store.count_meeting(mid) > 0


def test_reindex_does_not_duplicate_chunks(client, container):
    mid = upload(client, ("sprint.txt", SPRINT, "text/plain")).json()["items"][0]["meeting_id"]
    before = container.vector_store.count_meeting(mid)
    from app.services.meetings import MeetingService

    MeetingService(container).index_meeting(mid)
    assert container.vector_store.count_meeting(mid) == before
    with container.session_factory() as s:
        assert s.scalar(select(func.count()).select_from(Chunk)) == before


def test_delete_removes_everything(client, container):
    mid = upload(client, ("sprint.txt", SPRINT, "text/plain")).json()["items"][0]["meeting_id"]
    r = client.delete(f"/api/v1/meetings/{mid}")
    assert r.status_code == 204 and r.content == b""
    assert client.get(f"/api/v1/meetings/{mid}").status_code == 404
    assert container.vector_store.count_meeting(mid) == 0
    assert client.delete(f"/api/v1/meetings/{mid}").status_code == 204


def test_delete_failure_keeps_meeting_excluded_and_retryable(client, container, monkeypatch):
    mid = upload(client, ("sprint.txt", SPRINT, "text/plain")).json()["items"][0]["meeting_id"]
    original = container.vector_store.delete_meeting
    monkeypatch.setattr(
        container.vector_store,
        "delete_meeting",
        lambda _mid: (_ for _ in ()).throw(RuntimeError("down")),
    )
    r = client.delete(f"/api/v1/meetings/{mid}")
    assert r.status_code == 503 and r.json()["error"]["code"] == "DELETE_FAILED"
    lifecycle = client.get(f"/api/v1/meetings/{mid}").json()
    assert lifecycle == {
        "id": mid,
        "status": "deleting",
        "error_code": "DELETE_FAILED",
        "updated_at": lifecycle["updated_at"],
    }
    assert client.get(f"/api/v1/meetings/{mid}/transcript").status_code == 409

    monkeypatch.setattr(container.vector_store, "delete_meeting", original)
    assert client.delete(f"/api/v1/meetings/{mid}").status_code == 204
