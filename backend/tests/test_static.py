from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import make_container, make_settings


def _dist(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>MeetIQ</title>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside dist", encoding="utf-8")
    return dist


def _client(tmp_path: Path, **overrides) -> TestClient:
    settings = make_settings(tmp_path / "data", **overrides)
    container = make_container(settings)
    return TestClient(create_app(settings, lambda _s: container))


def test_serves_index_assets_and_spa_fallback(tmp_path: Path) -> None:
    with _client(tmp_path, frontend_dist=_dist(tmp_path)) as client:
        index = client.get("/")
        assert index.status_code == 200
        assert "MeetIQ" in index.text
        assert client.get("/assets/app.js").text == "console.log(1)"
        deep = client.get("/meetings/123")
        assert deep.status_code == 200
        assert "MeetIQ" in deep.text


def test_api_paths_never_fall_back_to_index(tmp_path: Path) -> None:
    with _client(tmp_path, frontend_dist=_dist(tmp_path)) as client:
        response = client.get("/api/v1/does-not-exist")
        assert response.status_code == 404
        assert response.headers["content-type"].startswith("application/json")
        assert client.get("/api/v1/health").status_code == 200


def test_path_traversal_does_not_escape_dist(tmp_path: Path) -> None:
    with _client(tmp_path, frontend_dist=_dist(tmp_path)) as client:
        for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/assets/..%2F..%2Fsecret.txt"):
            response = client.get(path)
            assert "outside dist" not in response.text


def test_no_frontend_routes_without_setting(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        assert client.get("/").status_code == 404
