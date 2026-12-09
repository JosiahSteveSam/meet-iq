"""Parse `[HH:MM:SS] Speaker: text` transcripts into ordered speaker turns (PRD §4.2)."""

import re
from dataclasses import dataclass

MAX_SPEAKER_CHARS = 120

_TIMESTAMP_PREFIX = re.compile(r"^\[\d+:\d{2}:\d{2}\]")
_HEADER = re.compile(r"^\[(\d+):(\d{2}):(\d{2})\]\s*(.*)$")
_SPEAKER = re.compile(r"^([^:]+):(.*)$")


@dataclass(frozen=True)
class ParsedTurn:
    ordinal: int
    speaker: str
    start_ms: int
    text: str
    end_ms: int | None = None


class TranscriptParseError(Exception):
    def __init__(self, message: str, line: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.line = line


def parse_transcript(raw: bytes) -> list[ParsedTurn]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise TranscriptParseError("The file is not valid UTF-8 text.") from exc

    # Each open turn: [speaker, start_ms, text lines, header line number]
    turns: list[tuple[str, int, list[str], int]] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        if _TIMESTAMP_PREFIX.match(stripped):
            turns.append(_parse_header(stripped, line_no, turns[-1][1] if turns else 0))
        elif turns:
            turns[-1][2].append(stripped)
        else:
            raise TranscriptParseError(
                f"Expected a timestamp and speaker on line {line_no}, "
                "e.g. [00:00:12] Sarah: Hello.",
                line_no,
            )

    if not turns:
        raise TranscriptParseError("The transcript contains no speaker turns.")

    parsed: list[ParsedTurn] = []
    for ordinal, (speaker, start_ms, lines, line_no) in enumerate(turns):
        body = "\n".join(part for part in lines if part)
        if not body:
            raise TranscriptParseError(f"Speaker turn on line {line_no} has no text.", line_no)
        parsed.append(ParsedTurn(ordinal, speaker, start_ms, body))
    return parsed


def _parse_header(
    line: str, line_no: int, previous_start_ms: int
) -> tuple[str, int, list[str], int]:
    header = _HEADER.match(line)
    if header is None:  # guarded by _TIMESTAMP_PREFIX, kept for type narrowing
        raise TranscriptParseError(f"Invalid timestamp on line {line_no}.", line_no)
    hours, minutes, seconds, rest = header.groups()
    if int(minutes) > 59 or int(seconds) > 59:
        raise TranscriptParseError(
            f"Invalid timestamp on line {line_no}: minutes and seconds must be 00-59.", line_no
        )
    speaker_match = _SPEAKER.match(rest)
    if speaker_match is None or not speaker_match.group(1).strip():
        raise TranscriptParseError(f"Missing speaker label on line {line_no}.", line_no)
    speaker = speaker_match.group(1).strip()
    if len(speaker) > MAX_SPEAKER_CHARS:
        raise TranscriptParseError(
            f"Speaker label on line {line_no} exceeds {MAX_SPEAKER_CHARS} characters.", line_no
        )
    start_ms = ((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000
    if start_ms < previous_start_ms:
        raise TranscriptParseError(
            f"Timestamp on line {line_no} is earlier than the previous turn.", line_no
        )
    return speaker, start_ms, [speaker_match.group(2).strip()], line_no
