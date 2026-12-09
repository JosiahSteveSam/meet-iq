from app.rag.chunker import ChunkDraft, build_index_text, chunk_turns, render_spans
from app.rag.parser import ParsedTurn


def count(text: str) -> int:
    return len(text.split())


def turns_of(*texts: str) -> list[ParsedTurn]:
    return [ParsedTurn(i, f"S{i % 2}", i * 1000, t) for i, t in enumerate(texts)]


def by_ordinal(turns: list[ParsedTurn]) -> dict[int, ParsedTurn]:
    return {t.ordinal: t for t in turns}


def coverage(turns: list[ParsedTurn], chunks: list[ChunkDraft]) -> dict[int, set[int]]:
    covered: dict[int, set[int]] = {t.ordinal: set() for t in turns}
    for chunk in chunks:
        for span in chunk.spans:
            covered[span.turn_ordinal].update(range(span.char_start, span.char_end))
    return covered


SHORT = turns_of(
    "We ship auth first.",
    "Agreed, payments later.",
    "I will own the API.",
    "Frontend follows the API.",
    "QA needs a staging build.",
    "Release target is December fifteen.",
)


def test_groups_whole_turns_under_target():
    chunks = chunk_turns(SHORT, count, target_tokens=12, max_tokens=20, overlap_turns=0)
    assert len(chunks) > 1
    for chunk in chunks:
        assert chunk.token_count <= 20
        for span in chunk.spans:
            turn = SHORT[span.turn_ordinal]
            assert (span.char_start, span.char_end) == (0, len(turn.text))


def test_overlap_repeats_previous_whole_turn():
    chunks = chunk_turns(SHORT, count, target_tokens=12, max_tokens=20, overlap_turns=1)
    for previous, current in zip(chunks, chunks[1:], strict=False):
        assert current.spans[0].turn_ordinal == previous.spans[-1].turn_ordinal


def test_long_turn_split_at_sentences_then_words():
    sentence = "This sentence has exactly eight words in it. "
    turns = turns_of((sentence * 12 + "and then " + "word " * 40).strip())  # parser strips
    chunks = chunk_turns(turns, count, target_tokens=15, max_tokens=20, overlap_turns=1)
    spans = [s for c in chunks for s in c.spans]
    assert spans[0].char_start == 0
    assert spans[-1].char_end == len(turns[0].text)
    text = turns[0].text
    for a, b in zip(spans, spans[1:], strict=False):
        assert a.char_end <= b.char_start
        assert text[a.char_end : b.char_start].strip() == ""  # only whitespace between pieces
    assert all(c.token_count <= 20 for c in chunks)
    assert all(count(render_spans(by_ordinal(turns), c.spans)) == c.token_count for c in chunks)


def test_every_character_is_covered():
    turns = turns_of(*[t.text for t in SHORT], ("Ship it 🚀 now. " * 10).strip())
    chunks = chunk_turns(turns, count, target_tokens=10, max_tokens=14, overlap_turns=1)
    for turn in turns:
        covered = coverage(turns, chunks)[turn.ordinal]
        # whitespace between sentence pieces may be a span boundary; all text characters are kept
        missing = {i for i in range(len(turn.text)) if i not in covered}
        assert all(turn.text[i].isspace() for i in missing)


def test_deterministic():
    first = chunk_turns(SHORT, count, target_tokens=12, max_tokens=20)
    assert first == chunk_turns(SHORT, count, target_tokens=12, max_tokens=20)
    assert [c.ordinal for c in first] == list(range(len(first)))


def test_forward_progress_on_single_huge_word():
    turns = turns_of("x" * 50)
    chunks = chunk_turns(turns, lambda s: len(s), target_tokens=1, max_tokens=1)
    assert chunks
    assert all(s.char_end > s.char_start for c in chunks for s in c.spans)


def test_render_and_index_text():
    spans = chunk_turns(SHORT[:1], count, target_tokens=50, max_tokens=60)[0].spans
    body = render_spans(by_ordinal(SHORT), spans)
    assert body == "S0: We ship auth first."
    assert build_index_text("Kickoff", None, body) == (
        "Meeting: Kickoff\nDate: unknown\nS0: We ship auth first."
    )
