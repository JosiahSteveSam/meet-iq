"""Validate model answers against the evidence actually supplied (Tech Design §6.5).

The model may only cite server-generated labels; inline `[n]` markers must map one-to-one onto
`citation_labels`. Excerpts shown to users are rebuilt from SQL, never taken from model output.
Valid labels prove provenance, not that the cited text supports the claim (that is evaluated).
"""

import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from app.rag.evidence import EvidenceItem

_MARKER = re.compile(r"\[([0-9]+)\]")  # ASCII only: "\d" would accept other scripts' digits
_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)

AnswerStatus = Literal["answered", "partial", "insufficient_evidence"]


class ModelAnswer(BaseModel):
    answer: str = Field(min_length=1)
    answer_status: AnswerStatus
    citation_labels: list[str]
    coverage_note: str | None = None


@dataclass(frozen=True)
class ValidatedCitation:
    number: int
    evidence: EvidenceItem


class CitationError(ValueError):
    pass


def validate_answer(
    raw: str, evidence: list[EvidenceItem]
) -> tuple[ModelAnswer, list[ValidatedCitation]]:
    text = raw.strip()
    fenced = _FENCE.match(text)
    if fenced:
        text = fenced.group(1)
    try:
        answer = ModelAnswer.model_validate_json(text)
    except ValidationError as exc:
        raise CitationError(f"Output is not valid answer JSON: {exc.errors()[0]['msg']}") from exc
    if not answer.answer.strip():
        raise CitationError("answer must not be blank")

    labels = answer.citation_labels
    if len(set(labels)) != len(labels):
        raise CitationError("citation_labels must not repeat a label")
    by_label = {item.label: item for item in evidence}
    unknown = [label for label in labels if label not in by_label]
    if unknown:
        raise CitationError(f"Unknown evidence labels: {', '.join(unknown)}")

    markers = {int(n) for n in _MARKER.findall(answer.answer)}
    expected = set(range(1, len(labels) + 1))
    if markers != expected:
        raise CitationError(
            "Inline markers must be [1]..[n] matching citation_labels order, each used at least "
            f"once; found {sorted(markers)} for {len(labels)} labels"
        )
    if answer.answer_status in ("answered", "partial") and not labels:
        raise CitationError(f"answer_status '{answer.answer_status}' requires citations")

    citations = [
        ValidatedCitation(number=i, evidence=by_label[label])
        for i, label in enumerate(labels, start=1)
    ]
    return answer, citations
