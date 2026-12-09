"""Qdrant access for chunk vectors (Backend Schema §4).

The index is derived from SQLite: payloads carry filter fields only, never transcript text.
Every search is restricted to an explicit list of meeting IDs.
"""

import logging
from dataclasses import dataclass, field
from typing import Any

from qdrant_client import QdrantClient, models

from app.providers.base import SparseVector

logger = logging.getLogger("meetiq.vector_store")

DENSE = "dense"
SPARSE = "bm25"


@dataclass(frozen=True)
class ChunkPoint:
    chunk_id: str
    meeting_id: str
    dense: list[float]
    sparse: SparseVector
    payload: dict[str, Any] = field(default_factory=dict)


class VectorStore:
    def __init__(self, client: QdrantClient, collection: str, dense_dim: int) -> None:
        self.client = client
        self.collection = collection
        self.dense_dim = dense_dim

    def ensure_collection(self) -> None:
        if self.client.collection_exists(self.collection):
            return
        self.client.create_collection(
            self.collection,
            vectors_config={
                DENSE: models.VectorParams(size=self.dense_dim, distance=models.Distance.COSINE)
            },
            sparse_vectors_config={SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF)},
        )

    def is_available(self) -> bool:
        try:
            self.client.get_collection(self.collection)
        except Exception:  # health probe: any client failure means unavailable, and is logged
            logger.warning("vector store unavailable", exc_info=True)
            return False
        return True

    def upsert(self, points: list[ChunkPoint]) -> None:
        if not points:
            return
        self.client.upsert(
            self.collection,
            points=[
                models.PointStruct(
                    id=p.chunk_id,
                    vector={
                        DENSE: p.dense,
                        SPARSE: models.SparseVector(
                            indices=p.sparse.indices, values=p.sparse.values
                        ),
                    },
                    payload={**p.payload, "meeting_id": p.meeting_id},
                )
                for p in points
            ],
            wait=True,
        )

    def search_dense(self, vector: list[float], meeting_ids: list[str], limit: int) -> list[str]:
        return self._search(vector, DENSE, meeting_ids, limit)

    def search_sparse(self, vector: SparseVector, meeting_ids: list[str], limit: int) -> list[str]:
        if not vector.indices:
            return []
        query = models.SparseVector(indices=vector.indices, values=vector.values)
        return self._search(query, SPARSE, meeting_ids, limit)

    def delete_meeting(self, meeting_id: str) -> None:
        self.client.delete(
            self.collection,
            points_selector=models.FilterSelector(filter=_meeting_filter([meeting_id])),
            wait=True,
        )

    def count_meeting(self, meeting_id: str) -> int:
        result = self.client.count(
            self.collection, count_filter=_meeting_filter([meeting_id]), exact=True
        )
        return result.count

    def _search(
        self,
        query: list[float] | models.SparseVector,
        using: str,
        meeting_ids: list[str],
        limit: int,
    ) -> list[str]:
        if not meeting_ids:
            return []
        response = self.client.query_points(
            self.collection,
            query=query,
            using=using,
            query_filter=_meeting_filter(meeting_ids),
            limit=limit,
            with_payload=False,
        )
        return [str(point.id) for point in response.points]


def _meeting_filter(meeting_ids: list[str]) -> models.Filter:
    return models.Filter(
        must=[models.FieldCondition(key="meeting_id", match=models.MatchAny(any=meeting_ids))]
    )
