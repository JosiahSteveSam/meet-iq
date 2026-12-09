import pytest

from app.rag.parser import TranscriptParseError, parse_transcript

VALID = (
    b"[00:00:12] Sarah: Let's prioritize authentication.\n"
    b"[00:00:28] Alex: I can do it by Friday.\n"
    b"  It depends on SSO.\n"
)


def test_parses_turns_and_continuations():
    turns = parse_transcript(VALID)
    assert [(t.ordinal, t.speaker, t.start_ms) for t in turns] == [
        (0, "Sarah", 12000),
        (1, "Alex", 28000),
    ]
    assert turns[0].text == "Let's prioritize authentication."
    assert turns[1].text == "I can do it by Friday.\nIt depends on SSO."


def test_bom_crlf_and_unicode():
    turns = parse_transcript("﻿[00:00:01] Zoë: Café ✅\r\n[00:00:02] Li: ok\r\n".encode())
    assert turns[0].speaker == "Zoë"
    assert turns[0].text == "Café ✅"
    assert turns[1].text == "ok"


def test_hours_above_23_and_equal_starts():
    turns = parse_transcript(b"[25:00:00] A: x\n[25:00:00] B: y\n")
    assert turns[0].start_ms == turns[1].start_ms == 90_000_000


def test_blank_lines_between_turns_are_ignored():
    turns = parse_transcript(b"[00:00:01] A: x\n\n\n[00:00:02] B: y\n")
    assert [t.text for t in turns] == ["x", "y"]


@pytest.mark.parametrize(
    ("raw", "line"),
    [
        (b"hello\n", 1),  # text before first header
        (b"[00:00:05] A: x\n[00:00:01] B: y\n", 2),  # decreasing timestamp
        (b"[00:61:00] A: x\n", 1),  # minute out of range
        (b"[00:00:05] hello there\n", 1),  # timestamp without speaker
        (b"[00:00:05] A:   \n", 1),  # empty text
        (b"[00:00:05] " + b"S" * 121 + b": x\n", 1),  # speaker too long
    ],
)
def test_rejects_with_line(raw, line):
    with pytest.raises(TranscriptParseError) as e:
        parse_transcript(raw)
    assert e.value.line == line


@pytest.mark.parametrize("raw", [b"\xff\xfe\x00", b"", b"  \n\n"])
def test_rejects_invalid_utf8_and_empty(raw):
    with pytest.raises(TranscriptParseError):
        parse_transcript(raw)
