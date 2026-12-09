import math
from uuid import uuid4

import pytest
from qdrant_client import QdrantClient

from app.repositories.vector_store import ChunkPoint, VectorStore
from tests.fakes import FakeDense, FakeSparse

M1, M2 = str(uuid4()), str(uuid4())


def make_points(dense, sparse, rows: list[tuple[str, str]]) -> list[ChunkPoint]:
    texts = [text for _, text in rows]
    return [
        ChunkPoint(str(uuid4()), meeting_id, d, s, {"chunk_position": i})
        for i, ((meeting_id, _), d, s) in enumerate(
            zip(rows, dense.embed_documents(texts), sparse.embed_documents(texts), strict=True)
        )
    ]


@pytest.fixture
def fakes():
    return FakeDense(), FakeSparse()


@pytest.fixture
def store():
    s = VectorStore(QdrantClient(":memory:"), "test_chunks", dense_dim=384)
    s.ensure_collection()
    return s


@pytest.fixture
def seeded(store, fakes):
    dense, sparse = fakes
    points = make_points(
        dense,
        sparse,
        [
            (M1, "authentication api by friday"),
            (M1, "ticket AUTH-104 owned by alex"),
            (M2, "payment integration deferred"),
            (M2, "ticket AUTH-107 session timeout"),
        ],
    )
    store.upsert(points)
    return points


def test_search_respects_meeting_filter(store, fakes, seeded):
    dense, sparse = fakes
    m1_ids = {p.chunk_id for p in seeded if p.meeting_id == M1}
    dense_hits = store.search_dense(dense.embed_query("authentication"), [M2], limit=10)
    sparse_hits = store.search_sparse(sparse.embed_query("authentication"), [M2], limit=10)
    assert dense_hits  # M2 chunks are still returned, ranked by similarity
    assert not m1_ids & set(dense_hits)
    assert not m1_ids & set(sparse_hits)


def test_sparse_ranks_exact_term_first(store, fakes, seeded):
    _, sparse = fakes
    hits = store.search_sparse(sparse.embed_query("AUTH-104"), [M1, M2], limit=10)
    assert hits[0] == seeded[1].chunk_id


def test_empty_scope_returns_nothing(store, fakes, seeded):
    dense, _ = fakes
    assert store.search_dense(dense.embed_query("anything"), [], limit=10) == []


def test_delete_meeting_removes_points(store, seeded):
    assert store.count_meeting(M1) == 2
    store.delete_meeting(M1)
    assert store.count_meeting(M1) == 0
    assert store.count_meeting(M2) == 2


def test_ensure_collection_is_idempotent(store):
    store.ensure_collection()


@pytest.mark.models
def test_real_models_dims_and_hybrid(tmp_path):
    from app.providers.fastembed_provider import (
        FastEmbedDense,
        FastEmbedSparse,
        make_token_counter,
    )

    cache = tmp_path.parent / "meetiq-model-cache"
    dense = FastEmbedDense("BAAI/bge-small-en-v1.5", cache)
    sparse = FastEmbedSparse("Qdrant/bm25", cache)
    count = make_token_counter("BAAI/bge-small-en-v1.5", cache)

    vector = dense.embed_query("When is the release?")
    assert dense.dim == len(vector) == 384
    assert all(math.isfinite(v) for v in vector)
    sv = sparse.embed_documents(["Alex owns AUTH-104"])[0]
    assert len(set(sv.indices)) == len(sv.indices)
    assert count("hello world") >= 4  # includes [CLS] and [SEP]

    client = QdrantClient(path=str(tmp_path / "vectors"))
    store = VectorStore(client, "smoke", dense_dim=384)
    store.ensure_collection()
    store.upsert(
        make_points(
            dense,
            sparse,
            [(M1, "Release target is December 15."), (M2, "Payment integration is deferred.")],
        )
    )
    assert store.search_dense(dense.embed_query("release date"), [M1, M2], 5)
    assert store.search_sparse(sparse.embed_query("payment"), [M1, M2], 5)
    client.close()
