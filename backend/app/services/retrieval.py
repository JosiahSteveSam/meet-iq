"""Hybrid retrieval: dense + BM25 candidates, SQL recheck, then app-side RRF (Tech Design §6.2).

Scope is enforced twice: Qdrant only searches the allowed meeting IDs, and every candidate is
rechecked against SQLite so stale points or meetings that left `ready` are never returned.
"""

from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select

from app.core.container import Container
from app.models.tables import Chunk, Meeting
from app.rag.fusion import RetrievedChunk, rrf_fuse

RetrievalMode = Literal["hybrid", "dense", "sparse"]


@dataclass(frozen=True)
class RetrievalResult:
    chunks: list[RetrievedChunk]
    candidate_counts: dict[str, int]


class RetrievalService:
    def __init__(self, container: Container) -> None:
        self.c = container

    def ready_meeting_ids(self, meeting_ids: list[str]) -> list[str]:
        if not meeting_ids:
            return []
        with self.c.session_factory() as session:
            return list(
                session.scalars(
                    select(Meeting.id).where(Meeting.id.in_(meeting_ids), Meeting.status == "ready")
                )
            )

    def retrieve(
        self,
        dense_query: str,
        sparse_query: str,
        meeting_ids: list[str],
        mode: RetrievalMode = "hybrid",
    ) -> list[RetrievedChunk]:
        return self.search(dense_query, sparse_query, meeting_ids, mode).chunks

    def search(
        self,
        dense_query: str,
        sparse_query: str,
        meeting_ids: list[str],
        mode: RetrievalMode = "hybrid",
    ) -> RetrievalResult:
        settings = self.c.settings
        allowed = self.ready_meeting_ids(meeting_ids)
        if not allowed:
            return RetrievalResult([], {"dense": 0, "sparse": 0, "valid": 0, "selected": 0})

        dense_hits: list[str] = []
        sparse_hits: list[str] = []
        if mode in ("hybrid", "dense"):
            vector = self.c.dense.embed_query(dense_query)
            dense_hits = self.c.vector_store.search_dense(vector, allowed, settings.dense_top_k)
        if mode in ("hybrid", "sparse"):
            sparse_vector = self.c.sparse.embed_query(sparse_query)
            sparse_hits = self.c.vector_store.search_sparse(
                sparse_vector, allowed, settings.sparse_top_k
            )

        owners = self._valid_owners(set(dense_hits) | set(sparse_hits), allowed)
        dense_valid = [cid for cid in dense_hits if cid in owners]
        sparse_valid = [cid for cid in sparse_hits if cid in owners]
        dense_rank = {cid: i for i, cid in enumerate(dense_valid, start=1)}
        sparse_rank = {cid: i for i, cid in enumerate(sparse_valid, start=1)}

        fused = rrf_fuse([dense_valid, sparse_valid], k=settings.rrf_k)
        chunks = [
            RetrievedChunk(
                chunk_id=cid,
                meeting_id=owners[cid],
                fused_score=score,
                dense_rank=dense_rank.get(cid),
                sparse_rank=sparse_rank.get(cid),
            )
            for cid, score in fused[: settings.final_top_k]
        ]
        counts = {
            "dense": len(dense_hits),
            "sparse": len(sparse_hits),
            "valid": len(owners),
            "selected": len(chunks),
        }
        return RetrievalResult(chunks, counts)

    def _valid_owners(self, chunk_ids: set[str], allowed: list[str]) -> dict[str, str]:
        """Map chunk IDs that still exist in SQL, in a ready in-scope meeting, to their meeting."""
        if not chunk_ids:
            return {}
        with self.c.session_factory() as session:
            rows = session.execute(
                select(Chunk.id, Chunk.meeting_id)
                .join(Meeting, Meeting.id == Chunk.meeting_id)
                .where(
                    Chunk.id.in_(chunk_ids),
                    Chunk.meeting_id.in_(allowed),
                    Meeting.status == "ready",
                )
            ).all()
        return {chunk_id: meeting_id for chunk_id, meeting_id in rows}
