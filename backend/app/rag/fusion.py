from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: str
    meeting_id: str
    fused_score: float
    dense_rank: int | None
    sparse_rank: int | None


def rrf_fuse(ranked_lists: Sequence[Sequence[str]], k: int = 60) -> list[tuple[str, float]]:
    """Reciprocal Rank Fusion with one-based ranks: score(d) = sum 1 / (k + rank_i(d)).

    Lists missing a document contribute nothing. Ties break by ID ascending so output is stable.
    Raw similarity scores are deliberately ignored: dense and BM25 scores are not comparable.
    """
    scores: dict[str, float] = {}
    for ranked in ranked_lists:
        seen: set[str] = set()
        rank = 0
        for doc_id in ranked:
            if doc_id in seen:
                continue
            seen.add(doc_id)
            rank += 1
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))
