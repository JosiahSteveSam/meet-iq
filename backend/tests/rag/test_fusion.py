import pytest

from app.rag.fusion import rrf_fuse


def test_rrf_spec_fixture():  # Testing Strategy U04: A (1,3), B (2,-), C (3,1)
    fused = rrf_fuse([["a", "b", "c"], ["c", "x", "a"]], k=60)
    ids = [i for i, _ in fused]
    assert ids[:2] == ["a", "c"]  # equal scores, broken by id ascending
    assert fused[0][1] == pytest.approx(1 / 61 + 1 / 63)
    assert fused[1][1] == pytest.approx(fused[0][1])
    assert ids.index("b") > 1


def test_rrf_empty_and_single_list():
    assert rrf_fuse([]) == []
    assert rrf_fuse([[], []]) == []
    assert [i for i, _ in rrf_fuse([["z", "y", "x"]])] == ["z", "y", "x"]


def test_rrf_ignores_duplicate_ids_within_one_list():
    fused = dict(rrf_fuse([["a", "a", "b"]], k=60))
    assert fused["a"] == pytest.approx(1 / 61)
    assert fused["b"] == pytest.approx(1 / 62)  # second distinct id: a repeat costs no rank
