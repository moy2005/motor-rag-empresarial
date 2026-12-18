"""Señales de la búsqueda: solo números, calculados de las listas."""

from uuid import UUID

from motor_rag.retrieval.domain.fusion import Candidate, Source, fuse
from motor_rag.retrieval.domain.query import Query
from motor_rag.retrieval.domain.signals import measure

DOC = UUID(int=99)


def c(n: int, strength: float) -> Candidate:
    return Candidate(UUID(int=n), DOC, strength)


def test_strong_search_where_lists_agree() -> None:
    lists = {
        Source.SEMANTIC: [c(1, 0.82), c(2, 0.61), c(3, 0.55)],
        Source.LEXICAL: [c(1, 0.4), c(3, 0.1)],
        Source.CODE: [c(1, 1)],
    }
    query = Query.parse("¿Cuándo se usa el formato RH-11?")
    signals = measure(query, lists, fuse(lists))
    assert signals.semantic
    assert signals.semantic_top == 0.82
    assert round(signals.semantic_gap, 2) == 0.21
    assert round(signals.semantic_mean, 2) == 0.66
    assert (signals.lexical_top, signals.lexical_count) == (0.4, 2)
    assert (signals.code_count, signals.query_codes) == (1, 1)
    assert signals.query_words == 6
    assert round(signals.agreement, 2) == 0.67
    assert signals.first_in_both
    assert signals.fused_top > 0


def test_without_ai_or_matches_everything_is_zero() -> None:
    signals = measure(Query.parse("zzz"), {Source.LEXICAL: []}, [])
    values = signals.as_dict()
    assert values["semantic"] is False
    assert values["first_in_both"] is False
    assert all(
        value == 0
        for key, value in values.items()
        if key not in {"semantic", "first_in_both", "query_words"}
    )
