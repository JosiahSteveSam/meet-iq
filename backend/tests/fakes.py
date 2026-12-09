"""Deterministic test doubles for external providers. Test-only; never imported by app code."""

import json
import math
import re
import zlib
from collections import Counter

from app.providers.base import SparseVector

_TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def tokens(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


def count_words(text: str) -> int:
    return len(text.split())


class FakeDense:
    """Hashed bag-of-words vectors: texts sharing words are closer in cosine space."""

    def __init__(self, dim: int = 384) -> None:
        self.dim = dim

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dim
        for token in tokens(text):
            vector[zlib.crc32(token.encode()) % self.dim] += 1.0
        norm = math.sqrt(sum(v * v for v in vector))
        if norm == 0:
            vector[0], norm = 1.0, 1.0
        return [v / norm for v in vector]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


class FakeSparse:
    """Term-frequency sparse vectors keyed by a stable token hash (IDF applied by Qdrant)."""

    def _embed(self, text: str) -> SparseVector:
        counts = Counter(zlib.crc32(t.encode()) & 0x7FFFFFFF for t in tokens(text))
        indices = sorted(counts)
        return SparseVector(indices=indices, values=[float(counts[i]) for i in indices])

    def embed_documents(self, texts: list[str]) -> list[SparseVector]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> SparseVector:
        return self._embed(text)


class FakeLLM:
    """Scripted LLM: each call consumes the next entry (a string, or a function of messages)."""

    def __init__(self, script: list, model_id: str = "fake-model") -> None:
        self.script = list(script)
        self.model_id = model_id
        self.calls: list[list[dict[str, str]]] = []

    def generate(self, messages: list[dict[str, str]], max_tokens: int, json_mode: bool = True):
        from app.providers.base import LLMResult

        self.calls.append(messages)
        if not self.script:
            raise AssertionError("FakeLLM script exhausted")
        step = self.script.pop(0)
        content = step(messages) if callable(step) else step
        return LLMResult(content=content, model_id=self.model_id, input_tokens=10, output_tokens=5)


_LABEL = re.compile(r'label="(E\d+)"')


def cite_first(messages: list[dict[str, str]]) -> str:
    """Valid answer JSON citing the first evidence label in the prompt (abstains if none)."""
    found = _LABEL.search(messages[-1]["content"])
    if found is None:
        return json.dumps(
            {
                "answer": "Not found.",
                "answer_status": "insufficient_evidence",
                "citation_labels": [],
            }
        )
    return json.dumps(
        {
            "answer": "Authentication was prioritized. [1]",
            "answer_status": "answered",
            "citation_labels": [found.group(1)],
        }
    )


def auto_reply(messages: list[dict[str, str]]) -> str:
    """Answer rewrite prompts with a marked standalone question, everything else via cite_first."""
    if "standalone_question" in messages[0]["content"]:
        follow_up = messages[-1]["content"].rsplit("Follow-up question:", 1)[-1].strip()
        return json.dumps({"standalone_question": f"standalone {follow_up}"})
    return cite_first(messages)
