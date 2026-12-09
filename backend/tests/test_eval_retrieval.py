"""Unit tests for the retrieval evaluation runner's metrics and case integrity (no models)."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from app.rag.parser import parse_transcript

REPO = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("run_retrieval", REPO / "evals" / "run_retrieval.py")
assert _spec and _spec.loader
run_retrieval = importlib.util.module_from_spec(_spec)
# dataclasses resolve annotations through sys.modules during class creation.
sys.modules["run_retrieval"] = run_retrieval
_spec.loader.exec_module(run_retrieval)


def test_case_metrics_rank_recall_and_all_evidence() -> None:
    ranked = [{"a:1"}, {"b:2", "b:3"}, {"a:5"}]
    m = run_retrieval.case_metrics(ranked, gold={"b:3", "a:5", "c:9"}, k=8)
    assert m.first_rank == 2
    assert m.reciprocal_rank == pytest.approx(0.5)
    assert m.turn_recall == pytest.approx(2 / 3)
    assert m.all_evidence is False
    assert m.hit_at_1 is False and m.hit_at_3 is True


def test_case_metrics_respects_k_and_misses() -> None:
    ranked = [{"x:0"}, {"x:1"}, {"g:1"}]
    m = run_retrieval.case_metrics(ranked, gold={"g:1"}, k=2)
    assert m.first_rank is None
    assert m.reciprocal_rank == 0.0
    assert m.turn_recall == 0.0
    full = run_retrieval.case_metrics(ranked, gold={"g:1"}, k=3)
    assert full.all_evidence is True and full.reciprocal_rank == pytest.approx(1 / 3)


def test_cases_reference_existing_fixture_turns() -> None:
    sample = REPO / "sample_data"
    manifest = json.loads((sample / "manifest.json").read_text(encoding="utf-8"))
    counts = {
        e["demo_key"]: len(parse_transcript((sample / e["file"]).read_bytes())) for e in manifest
    }
    cases = json.loads((REPO / "evals" / "retrieval_cases.json").read_text(encoding="utf-8"))
    assert len({c["case_id"] for c in cases}) == len(cases)
    for case in cases:
        assert case["answerable"] == bool(case["gold_turn_keys"]), case["case_id"]
        for key in case["gold_turn_keys"]:
            demo_key, ordinal = key.split(":")
            assert 0 <= int(ordinal) < counts[demo_key], f"{case['case_id']}: {key}"
