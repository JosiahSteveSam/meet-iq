"""Group speaker turns into embedding-sized chunks with exact source spans (Tech Design §5.3).

Whole turns are kept together where possible; a turn that exceeds the budget on its own is
split at sentence boundaries, then word boundaries. Offsets are Python str indices (code points).
"""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

TokenCounter = Callable[[str], int]

_SENTENCE = re.compile(r"\S.*?(?:[.!?]+(?=\s)|\Z)", re.DOTALL)
_WORD = re.compile(r"\S+")


class TurnLike(Protocol):
    @property
    def ordinal(self) -> int: ...
    @property
    def speaker(self) -> str: ...
    @property
    def text(self) -> str: ...


@dataclass(frozen=True)
class TurnSpan:
    turn_ordinal: int
    char_start: int
    char_end: int


@dataclass(frozen=True)
class ChunkDraft:
    ordinal: int
    spans: tuple[TurnSpan, ...]
    token_count: int


def render_spans(turns_by_ordinal: Mapping[int, TurnLike], spans: Sequence[TurnSpan]) -> str:
    lines = []
    for span in spans:
        turn = turns_by_ordinal[span.turn_ordinal]
        lines.append(f"{turn.speaker}: {turn.text[span.char_start : span.char_end]}")
    return "\n".join(lines)


def build_index_text(title: str, meeting_date: str | None, body: str) -> str:
    return f"Meeting: {title}\nDate: {meeting_date or 'unknown'}\n{body}"


def chunk_turns(
    turns: Sequence[TurnLike],
    count_tokens: TokenCounter,
    *,
    target_tokens: int,
    max_tokens: int,
    overlap_turns: int = 1,
) -> list[ChunkDraft]:
    by_ordinal = {t.ordinal: t for t in turns}

    def tokens(spans: Sequence[TurnSpan]) -> int:
        return count_tokens(render_spans(by_ordinal, spans))

    def is_whole(span: TurnSpan) -> bool:
        return span.char_start == 0 and span.char_end == len(by_ordinal[span.turn_ordinal].text)

    pieces: list[TurnSpan] = []
    for turn in turns:
        whole = TurnSpan(turn.ordinal, 0, len(turn.text))
        if tokens([whole]) <= max_tokens:
            pieces.append(whole)
        else:
            pieces.extend(_split_turn(turn, lambda s: tokens([s]) <= max_tokens))

    chunks: list[ChunkDraft] = []
    current: list[TurnSpan] = []
    overlap_len = 0  # leading pieces of `current` repeated from the previous chunk

    def emit() -> None:
        chunks.append(ChunkDraft(len(chunks), tuple(current), tokens(current)))

    for piece in pieces:
        if len(current) > overlap_len and tokens([*current, piece]) > target_tokens:
            emit()
            overlap = current[-overlap_turns:] if overlap_turns else []
            if (
                overlap
                and all(is_whole(s) for s in overlap)
                and (tokens([*overlap, piece]) <= max_tokens)
            ):
                current, overlap_len = [*overlap, piece], len(overlap)
            else:
                current, overlap_len = [piece], 0
        else:
            current.append(piece)
    if len(current) > overlap_len:
        emit()
    return chunks


def _split_turn(turn: TurnLike, fits: Callable[[TurnSpan], bool]) -> list[TurnSpan]:
    """Pack sentences into fitting spans; oversized sentences fall back to words."""
    sentences = [(m.start(), m.end()) for m in _SENTENCE.finditer(turn.text)]
    return _pack(turn, sentences, fits, split_further=True)


def _pack(
    turn: TurnLike,
    units: list[tuple[int, int]],
    fits: Callable[[TurnSpan], bool],
    *,
    split_further: bool,
) -> list[TurnSpan]:
    pieces: list[TurnSpan] = []
    current: TurnSpan | None = None
    for start, end in units:
        candidate = TurnSpan(turn.ordinal, current.char_start if current else start, end)
        if fits(candidate):
            current = candidate
            continue
        if current is not None:
            pieces.append(current)
            current = None
        unit = TurnSpan(turn.ordinal, start, end)
        if fits(unit):
            current = unit
        elif split_further:
            words = [
                (start + m.start(), start + m.end()) for m in _WORD.finditer(turn.text[start:end])
            ]
            pieces.extend(_pack(turn, words, fits, split_further=False))
        else:
            pieces.append(unit)  # a single word over budget: keep it whole to guarantee progress
    if current is not None:
        pieces.append(current)
    return pieces
