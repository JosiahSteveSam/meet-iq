"""Deterministic test doubles for external providers. Test-only; never imported by app code."""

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
