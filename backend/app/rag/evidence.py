"""Turn retrieved chunks into labelled, source-exact evidence (Tech Design §6.3).

Evidence is rebuilt from canonical SQL spans, never from vector payloads. Overlapping spans of
the same turn merge, whole chunks are dropped (never cut) to respect the token budget, and the
result is ordered chronologically so cross-meeting answers can reason about plan changes.
"""

from collections.abc import Callable
from dataclasses import dataclass

from app.rag.fusion import RetrievedChunk


@dataclass(frozen=True)
class SpanRef:
    chunk_id: str
    turn_id: str
    char_start: int
    char_end: int


@dataclass(frozen=True)
class TurnRef:
    turn_id: str
    meeting_id: str
    speaker: str
    start_ms: int
    text: str


@dataclass(frozen=True)
class MeetingRef:
    meeting_id: str
    title: str
    meeting_date: str | None


@dataclass(frozen=True)
class EvidenceItem:
    label: str
    turn_id: str
    meeting_id: str
    meeting_title: str
    meeting_date: str | None
    speaker: str
    start_ms: int
    char_start: int
    char_end: int
    excerpt: str


Intervals = dict[str, list[tuple[int, int]]]


def assemble_evidence(
    chunks: list[RetrievedChunk],
    spans: list[SpanRef],
    turns: dict[str, TurnRef],
    meetings: dict[str, MeetingRef],
    count_tokens: Callable[[str], int],
    budget: int,
) -> list[EvidenceItem]:
    spans_by_chunk: dict[str, list[SpanRef]] = {}
    for span in spans:
        turn = turns.get(span.turn_id)
        if turn is None or turn.meeting_id not in meetings:
            continue  # deleted between reads: never cite it
        spans_by_chunk.setdefault(span.chunk_id, []).append(span)

    selected: Intervals = {}
    for rank, chunk in enumerate(chunks):  # highest-ranked first
        candidate = {turn_id: list(ivs) for turn_id, ivs in selected.items()}
        for span in spans_by_chunk.get(chunk.chunk_id, []):
            candidate.setdefault(span.turn_id, []).append((span.char_start, span.char_end))
        candidate = {tid: _merge(ivs, turns[tid].text) for tid, ivs in candidate.items()}
        if rank > 0 and _tokens(candidate, turns, count_tokens) > budget:
            break  # lower-ranked chunks are dropped whole; cited spans are never truncated
        selected = candidate

    items = [
        (turns[turn_id], start, end)
        for turn_id, intervals in selected.items()
        for start, end in intervals
    ]
    items.sort(
        key=lambda entry: (
            meetings[entry[0].meeting_id].meeting_date or "9999-99-99",
            meetings[entry[0].meeting_id].title,
            entry[0].meeting_id,
            entry[0].start_ms,
            entry[1],
        )
    )
    return [
        EvidenceItem(
            label=f"E{number}",
            turn_id=turn.turn_id,
            meeting_id=turn.meeting_id,
            meeting_title=meetings[turn.meeting_id].title,
            meeting_date=meetings[turn.meeting_id].meeting_date,
            speaker=turn.speaker,
            start_ms=turn.start_ms,
            char_start=start,
            char_end=end,
            excerpt=turn.text[start:end],
        )
        for number, (turn, start, end) in enumerate(items, start=1)
    ]


def _merge(intervals: list[tuple[int, int]], text: str) -> list[tuple[int, int]]:
    """Merge overlapping intervals and those separated only by whitespace."""
    merged: list[tuple[int, int]] = []
    for start, end in sorted(intervals):
        if merged and text[merged[-1][1] : start].strip() == "":
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _tokens(
    selected: Intervals, turns: dict[str, TurnRef], count_tokens: Callable[[str], int]
) -> int:
    return sum(
        count_tokens(turns[turn_id].text[start:end])
        for turn_id, intervals in selected.items()
        for start, end in intervals
    )
