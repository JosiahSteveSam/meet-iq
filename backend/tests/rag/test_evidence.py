from app.rag.evidence import MeetingRef, SpanRef, TurnRef, assemble_evidence
from app.services.retrieval import RetrievedChunk
from tests.fakes import count_words

MEETINGS = {
    "kick": MeetingRef("kick", "Project Kickoff", "2026-11-16"),
    "stand": MeetingRef("stand", "Engineering Standup", "2026-12-08"),
    "nodate": MeetingRef("nodate", "Undated", None),
}
TURNS = {
    "t1": TurnRef("t1", "stand", "Sarah", 91_000, "The new release date is December 18."),
    "t2": TurnRef("t2", "kick", "Sarah", 62_000, "The release target is December 15, 2026."),
    "t3": TurnRef("t3", "nodate", "Li", 1_000, "Unrelated undated remark here."),
}


def chunk(cid: str, meeting: str, score: float) -> RetrievedChunk:
    return RetrievedChunk(cid, meeting, score, 1, 1)


def test_merges_overlap_and_orders_chronologically():
    chunks = [chunk("c1", "stand", 0.03), chunk("c2", "kick", 0.02), chunk("c3", "stand", 0.01)]
    spans = [
        SpanRef("c1", "t1", 0, 12),
        SpanRef("c2", "t2", 0, len(TURNS["t2"].text)),
        SpanRef("c3", "t1", 5, len(TURNS["t1"].text)),
    ]
    items = assemble_evidence(chunks, spans, TURNS, MEETINGS, count_words, budget=1000)
    assert [(i.label, i.turn_id) for i in items] == [("E1", "t2"), ("E2", "t1")]
    merged = items[1]
    assert (merged.char_start, merged.char_end) == (0, len(TURNS["t1"].text))
    assert merged.excerpt == TURNS["t1"].text
    assert (merged.meeting_title, merged.meeting_date, merged.speaker, merged.start_ms) == (
        "Engineering Standup",
        "2026-12-08",
        "Sarah",
        91_000,
    )


def test_undated_meetings_sort_last():
    chunks = [chunk("c3", "nodate", 0.03), chunk("c2", "kick", 0.02)]
    spans = [SpanRef("c3", "t3", 0, 9), SpanRef("c2", "t2", 0, 11)]
    items = assemble_evidence(chunks, spans, TURNS, MEETINGS, count_words, budget=1000)
    assert [i.meeting_id for i in items] == ["kick", "nodate"]


def test_budget_never_cuts_a_span():
    chunks = [chunk("c1", "stand", 0.03), chunk("c2", "kick", 0.02)]
    spans = [
        SpanRef("c1", "t1", 0, len(TURNS["t1"].text)),
        SpanRef("c2", "t2", 0, len(TURNS["t2"].text)),
    ]
    budget = count_words(TURNS["t1"].text) + 2  # fits the first chunk only
    items = assemble_evidence(chunks, spans, TURNS, MEETINGS, count_words, budget=budget)
    assert [i.turn_id for i in items] == ["t1"]
    assert items[0].excerpt == TURNS["t1"].text


def test_no_chunks_no_evidence():
    assert assemble_evidence([], [], TURNS, MEETINGS, count_words, budget=100) == []


def test_same_title_and_date_meetings_do_not_interleave():  # review finding 6
    meetings = {
        "a": MeetingRef("a", "Standup", "2026-12-08"),
        "b": MeetingRef("b", "Standup", "2026-12-08"),
    }
    turns = {
        "a1": TurnRef("a1", "a", "X", 1_000, "alpha one"),
        "a2": TurnRef("a2", "a", "X", 9_000, "alpha two"),
        "b1": TurnRef("b1", "b", "Y", 5_000, "beta one"),
    }
    chunks = [chunk("cb", "b", 0.03), chunk("ca", "a", 0.02)]
    spans = [
        SpanRef("cb", "b1", 0, 8),
        SpanRef("ca", "a1", 0, 9),
        SpanRef("ca", "a2", 0, 9),
    ]
    items = assemble_evidence(chunks, spans, turns, meetings, count_words, budget=1000)
    assert [i.turn_id for i in items] == ["a1", "a2", "b1"]


def test_turn_of_vanished_meeting_is_skipped():  # review finding 3: deletion between reads
    chunks = [chunk("c1", "stand", 0.03)]
    turns = {**TURNS, "tx": TurnRef("tx", "gone", "Z", 1, "orphan text")}
    spans = [SpanRef("c1", "t1", 0, 12), SpanRef("c1", "tx", 0, 6)]
    items = assemble_evidence(chunks, spans, turns, MEETINGS, count_words, budget=1000)
    assert [i.turn_id for i in items] == ["t1"]
