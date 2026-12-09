import pytest

from app.rag.citations import CitationError, validate_answer
from app.rag.evidence import EvidenceItem


def item(label: str, text: str = "We moved the release.") -> EvidenceItem:
    return EvidenceItem(
        label=label,
        turn_id=f"turn-{label}",
        meeting_id="m",
        meeting_title="Standup",
        meeting_date="2026-12-08",
        speaker="Sarah",
        start_ms=1000,
        char_start=0,
        char_end=len(text),
        excerpt=text,
    )


@pytest.fixture
def evidence():
    return [item("E1"), item("E2")]


def test_valid_answer_maps_markers(evidence):
    raw = (
        '{"answer":"Auth first [1]. Moved to Dec 18 [2].",'
        '"answer_status":"answered","citation_labels":["E2","E1"]}'
    )
    answer, cites = validate_answer(raw, evidence)
    assert answer.answer_status == "answered"
    assert [(c.number, c.evidence.label) for c in cites] == [(1, "E2"), (2, "E1")]


def test_repeated_marker_is_fine(evidence):
    raw = '{"answer":"A [1]. B [1].","answer_status":"answered","citation_labels":["E1"]}'
    _, cites = validate_answer(raw, evidence)
    assert len(cites) == 1


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        '{"answer":"x [1]","answer_status":"maybe","citation_labels":["E1"]}',  # bad status
        '{"answer":"x [1]","answer_status":"answered","citation_labels":["E99"]}',  # unknown label
        '{"answer":"x [2]","answer_status":"answered","citation_labels":["E1"]}',  # out of range
        '{"answer":"x","answer_status":"answered","citation_labels":[]}',  # needs citations
        '{"answer":"x","answer_status":"partial","citation_labels":[]}',  # needs citations
        '{"answer":"x [1] [2]","answer_status":"answered","citation_labels":["E1","E1"]}',  # dup
        '{"answer":"x [1]","answer_status":"answered","citation_labels":["E1","E2"]}',  # unused
        '{"answer":"x [E1]","answer_status":"answered","citation_labels":["E1"]}',  # wrong marker
        '{"answer":"","answer_status":"insufficient_evidence","citation_labels":[]}',  # empty
    ],
)
def test_invalid_answers_rejected(raw, evidence):
    with pytest.raises(CitationError):
        validate_answer(raw, evidence)


def test_insufficient_evidence_without_citations_ok(evidence):
    raw = (
        '{"answer":"The transcripts do not mention a budget.",'
        '"answer_status":"insufficient_evidence","citation_labels":[]}'
    )
    answer, cites = validate_answer(raw, evidence)
    assert answer.answer_status == "insufficient_evidence" and cites == []


def test_json_inside_code_fence_is_accepted(evidence):
    raw = '```json\n{"answer":"A [1]","answer_status":"answered","citation_labels":["E1"]}\n```'
    _, cites = validate_answer(raw, evidence)
    assert cites[0].evidence.label == "E1"


def test_non_ascii_digit_markers_rejected(evidence):  # review finding 4
    raw = '{"answer":"Cut [١]","answer_status":"answered","citation_labels":["E1"]}'
    with pytest.raises(CitationError):
        validate_answer(raw, evidence)
