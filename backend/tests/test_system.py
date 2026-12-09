from fastapi.testclient import TestClient


def test_health_degraded_without_llm(make_client):
    r = make_client(llm=None).get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["status"] == "degraded"
    assert r.json()["components"]["llm"] == "not_configured"
    assert r.headers["X-Request-ID"]


def test_health_reports_storage_components(make_client):
    components = make_client().get("/api/v1/health").json()["components"]
    assert components["database"] == "ok"
    assert components["vector_store"] == "ok"
    assert components["embeddings"] == "ready"


def test_health_ok_with_llm(make_client):
    r = make_client(llm=object()).get("/api/v1/health")
    assert r.json()["status"] == "ok"
    assert r.json()["components"]["llm"] == "configured"


def test_config_exposes_limits_not_secrets(make_client):
    r = make_client().get("/api/v1/config")
    body = r.json()
    assert body["limits"]["max_files"] == 5
    assert body["limits"]["transcript_max_bytes"] == 2097152
    assert body["limits"]["question_max_chars"] == 2000
    assert body["features"]["audio"] is False
    assert "key" not in r.text.lower()


def test_unknown_route_uses_error_envelope(make_client):
    r = make_client().get("/api/v1/nope")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "NOT_FOUND"
    assert r.json()["request_id"] == r.headers["X-Request-ID"]


def test_safe_incoming_request_id_is_reused_unsafe_is_replaced(make_client):
    client = make_client()
    assert (
        client.get("/api/v1/health", headers={"X-Request-ID": "abc-123"}).headers["X-Request-ID"]
        == "abc-123"
    )
    replaced = client.get("/api/v1/health", headers={"X-Request-ID": "bad\nvalue"})
    assert replaced.headers["X-Request-ID"] != "bad\nvalue"


def test_unhandled_error_is_generic_500_envelope(make_client):
    client = make_client()

    @client.app.get("/api/v1/boom")
    def boom() -> None:
        raise RuntimeError("secret internal detail")

    r = TestClient(client.app, raise_server_exceptions=False).get("/api/v1/boom")
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "secret internal detail" not in r.text
    assert r.json()["request_id"] == r.headers["X-Request-ID"]
