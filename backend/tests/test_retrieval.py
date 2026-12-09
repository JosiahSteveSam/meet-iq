from uuid import uuid4

from app.models.tables import Meeting
from app.repositories.vector_store import ChunkPoint
from app.services.retrieval import RetrievalService
from tests.test_meetings_api import SPRINT, upload

PAYMENTS = (
    b"[00:00:05] Sarah: Payment integration PAY-201 moves to next sprint.\n"
    b"[00:00:20] Alex: Then billing stays manual for now.\n"
)


def two_meetings(client) -> tuple[str, str]:
    items = upload(
        client, ("sprint.txt", SPRINT, "text/plain"), ("pay.txt", PAYMENTS, "text/plain")
    ).json()["items"]
    return items[0]["meeting_id"], items[1]["meeting_id"]


def test_retrieve_scoped_to_meeting(client, container):  # AC-05
    m1, m2 = two_meetings(client)
    results = RetrievalService(container).retrieve("payment billing", "payment billing", [m1])
    assert results
    assert {r.meeting_id for r in results} == {m1}


def test_retrieve_hybrid_ranks_and_scores(client, container):
    m1, m2 = two_meetings(client)
    results = RetrievalService(container).retrieve("PAY-201", "PAY-201", [m1, m2])
    assert results[0].meeting_id == m2
    assert results[0].sparse_rank == 1
    assert results[0].fused_score > 0
    scores = [r.fused_score for r in results]
    assert scores == sorted(scores, reverse=True)


def test_retrieve_drops_stale_points(client, container):
    m1, _ = two_meetings(client)
    stale_id = str(uuid4())
    vector = container.dense.embed_query("authentication friday")
    container.vector_store.upsert(
        [ChunkPoint(stale_id, m1, vector, container.sparse.embed_query("authentication"))]
    )
    results = RetrievalService(container).retrieve("authentication", "authentication", [m1])
    assert stale_id not in {r.chunk_id for r in results}


def test_non_ready_and_empty_scope_return_nothing(client, container):
    m1, _ = two_meetings(client)
    service = RetrievalService(container)
    assert service.retrieve("authentication", "authentication", []) == []
    assert service.retrieve("authentication", "authentication", [str(uuid4())]) == []
    # Vectors stay in Qdrant; only the canonical SQL state changes.
    with container.session_factory.begin() as session:
        session.get(Meeting, m1).status = "failed"
    assert service.retrieve("authentication", "authentication", [m1]) == []


def test_modes_dense_and_sparse(client, container):
    m1, m2 = two_meetings(client)
    service = RetrievalService(container)
    sparse_only = service.retrieve("payment", "payment", [m1, m2], mode="sparse")
    assert sparse_only and all(r.dense_rank is None for r in sparse_only)
    dense_only = service.retrieve("payment", "payment", [m1, m2], mode="dense")
    assert dense_only and all(r.sparse_rank is None for r in dense_only)


def test_final_top_k_limits_results(make_client):
    client = make_client(final_top_k=1)
    container = client.app.state.container
    m1, m2 = two_meetings(client)
    assert len(RetrievalService(container).retrieve("sprint", "sprint", [m1, m2])) == 1
