import json

import pytest

from app.core.settings import REPO_ROOT
from app.rag.parser import parse_transcript

SAMPLE_DIR = REPO_ROOT / "sample_data"
MANIFEST = json.loads((SAMPLE_DIR / "manifest.json").read_text(encoding="utf-8"))


def test_demo_is_idempotent_and_restorable(client):  # AC-02
    first = client.post("/api/v1/meetings/demo").json()["items"]
    assert [i["outcome"] for i in first] == ["created"] * 5
    second = client.post("/api/v1/meetings/demo").json()["items"]
    assert [i["outcome"] for i in second] == ["existing"] * 5
    assert [i["meeting_id"] for i in second] == [i["meeting_id"] for i in first]

    assert client.delete(f"/api/v1/meetings/{first[0]['meeting_id']}").status_code == 204
    third = client.post("/api/v1/meetings/demo").json()["items"]
    assert [i["outcome"] for i in third].count("created") == 1
    assert client.get("/api/v1/meetings").json()["total"] == 5


def test_demo_meetings_ready_with_dates(client):
    items = client.post("/api/v1/meetings/demo").json()["items"]
    by_key = {i["demo_key"]: i["meeting_id"] for i in items}
    for entry in MANIFEST:
        m = client.get(f"/api/v1/meetings/{by_key[entry['demo_key']]}").json()
        assert (m["status"], m["source_type"]) == ("ready", "demo")
        assert (m["title"], m["meeting_date"]) == (entry["title"], entry["meeting_date"])


@pytest.mark.parametrize(
    ("key", "facts"),
    [
        ("kickoff", ["December 15, 2026", "mobile app is out of scope"]),
        ("design", ["AUTH-104", "AUTH-107", "magic links", "PAY-201"]),
        ("planning", ["by Friday", "PAY-201 is deferred", "someone should update"]),
        ("standup", ["certificate is still pending from IT", "December 18"]),
        ("review", ["December 18 is confirmed", "load testing"]),
    ],
)
def test_fixtures_parse_and_contain_narrative_facts(key, facts):
    entry = next(e for e in MANIFEST if e["demo_key"] == key)
    turns = parse_transcript((SAMPLE_DIR / entry["file"]).read_bytes())
    assert 20 <= len(turns) <= 35
    text = "\n".join(t.text for t in turns)
    for fact in facts:
        assert fact in text
