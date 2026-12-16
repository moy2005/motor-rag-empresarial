"""Reciprocal Rank Fusion y diversificación por documento."""

from uuid import UUID, uuid4

import pytest
from hypothesis import given
from hypothesis import strategies as st

from motor_rag.retrieval.domain.fusion import Candidate, Source, diversify, fuse

DOC_A, DOC_B, DOC_C = uuid4(), uuid4(), uuid4()


def chunk(n: int) -> UUID:
    return UUID(int=n)


def candidate(n: int, document: UUID = DOC_A) -> Candidate:
    return Candidate(chunk(n), document)


class TestFuse:
    def test_score_is_the_sum_of_reciprocal_ranks(self) -> None:
        [first, second] = fuse(
            {
                Source.SEMANTIC: [candidate(1), candidate(2)],
                Source.LEXICAL: [candidate(2)],
            }
        )
        assert first.chunk_id == chunk(2)
        assert first.score == pytest.approx(1 / 62 + 1 / 61)
        assert first.rank_in(Source.SEMANTIC) == 2
        assert first.rank_in(Source.LEXICAL) == 1
        assert second.score == pytest.approx(1 / 61)
        assert second.rank_in(Source.LEXICAL) is None

    def test_in_both_lists_beats_first_in_one(self) -> None:
        semantic = [candidate(n) for n in (1, 2, 3)]
        lexical = [candidate(n) for n in (9, 3)]
        ranked = fuse({Source.SEMANTIC: semantic, Source.LEXICAL: lexical})
        assert ranked[0].chunk_id == chunk(3)

    def test_ties_are_deterministic(self) -> None:
        lists = {Source.SEMANTIC: [candidate(5)], Source.LEXICAL: [candidate(4)]}
        assert [r.chunk_id for r in fuse(lists)] == [chunk(4), chunk(5)]

    def test_repeated_chunk_counts_once_per_list(self) -> None:
        [only] = fuse({Source.LEXICAL: [candidate(1), candidate(1)]})
        assert only.score == pytest.approx(1 / 61)

    def test_empty(self) -> None:
        assert fuse({}) == []


class TestDiversify:
    def test_caps_each_document_then_fills(self) -> None:
        ranked = fuse(
            {
                Source.LEXICAL: [
                    candidate(1, DOC_A),
                    candidate(2, DOC_A),
                    candidate(3, DOC_A),
                    candidate(4, DOC_B),
                    candidate(5, DOC_C),
                ]
            }
        )
        chosen = diversify(ranked, per_document=2, limit=5)
        assert [c.chunk_id for c in chosen] == [chunk(n) for n in (1, 2, 4, 5, 3)]

    def test_limit(self) -> None:
        ranked = fuse({Source.LEXICAL: [candidate(n, uuid4()) for n in range(20)]})
        assert len(diversify(ranked, per_document=1, limit=7)) == 7

    def test_rejects_zero_per_document(self) -> None:
        with pytest.raises(ValueError, match="per_document"):
            diversify([], per_document=0, limit=5)


ids = st.integers(min_value=1, max_value=30)
docs = st.sampled_from([DOC_A, DOC_B, DOC_C])
lists = st.lists(st.tuples(ids, docs), max_size=20)


@given(semantic=lists, lexical=lists)
def test_fusion_keeps_every_chunk_once_sorted_by_score(
    semantic: list[tuple[int, UUID]], lexical: list[tuple[int, UUID]]
) -> None:
    # Un fragmento siempre es del mismo documento.
    owner: dict[int, UUID] = {}
    for n, document in semantic + lexical:
        owner.setdefault(n, document)
    ranked = fuse(
        {
            Source.SEMANTIC: [candidate(n, owner[n]) for n, _ in semantic],
            Source.LEXICAL: [candidate(n, owner[n]) for n, _ in lexical],
        }
    )
    assert {r.chunk_id for r in ranked} == {chunk(n) for n, _ in semantic + lexical}
    assert len(ranked) == len({r.chunk_id for r in ranked})
    scores = [r.score for r in ranked]
    assert scores == sorted(scores, reverse=True)


@given(items=lists, per_document=st.integers(min_value=1, max_value=4))
def test_diversify_is_a_reordering(items: list[tuple[int, UUID]], per_document: int) -> None:
    owner: dict[int, UUID] = {}
    for n, document in items:
        owner.setdefault(n, document)
    ranked = fuse({Source.LEXICAL: [candidate(n, owner[n]) for n, _ in items]})
    chosen = diversify(ranked, per_document=per_document, limit=len(ranked))
    assert sorted(c.chunk_id for c in chosen) == sorted(r.chunk_id for r in ranked)
    head = chosen[: len({r.document_id for r in ranked})]
    assert len({c.document_id for c in head}) == len(head) or per_document > 1
