"""Memoria de búsquedas: la misma persona no vuelve a gastar cuota; otra persona sí."""

from collections.abc import Sequence
from uuid import UUID, uuid4

from motor_rag.access.api import AccessScope, DepartmentRole, ReadFilter
from motor_rag.ai.api import FakeEmbeddings
from motor_rag.retrieval.application.search import memory_key, search
from motor_rag.retrieval.domain.fusion import Candidate, Ranked
from motor_rag.retrieval.domain.query import Query
from motor_rag.retrieval.domain.results import Passage
from motor_rag.retrieval.infrastructure.memory import CacheVectorMemory


class EmptyIndex:
    def __init__(self) -> None:
        self.vectors: list[list[float]] = []

    def semantic(
        self, _read: ReadFilter, _model: object, vector: list[float], **_: object
    ) -> list[Candidate]:
        self.vectors.append(vector)
        return []

    def lexical(self, *_: object, **__: object) -> list[Candidate]:
        return []

    def codes(self, *_: object, **__: object) -> list[Candidate]:
        return []

    def passages(self, _read: ReadFilter, _ranked: Sequence[Ranked]) -> list[Passage]:
        return []


def scope() -> AccessScope:
    return AccessScope(user_id=uuid4(), roles={uuid4(): DepartmentRole.READER})


def test_same_person_reuses_the_vector() -> None:
    embedder, index, memory, person = FakeEmbeddings(), EmptyIndex(), CacheVectorMemory(), scope()
    for text in ("Prima vacacional", "prima   VACACIONAL"):
        search(person, text, index=index, embedder=embedder, memory=memory)  # type: ignore[arg-type]
    assert len(embedder.calls) == 1
    # Vuelve en float32, como lo guarda pgvector: igual con 6 decimales.
    first, second = index.vectors
    assert [round(x, 6) for x in first] == [round(x, 6) for x in second]


def test_other_person_asks_again() -> None:
    embedder, index, memory = FakeEmbeddings(), EmptyIndex(), CacheVectorMemory()
    for person in (scope(), scope()):
        search(person, "prima vacacional", index=index, embedder=embedder, memory=memory)  # type: ignore[arg-type]
    assert len(embedder.calls) == 2


def test_the_key_never_holds_the_question() -> None:
    key = memory_key(UUID(int=1), FakeEmbeddings(), Query.parse("despidos de diciembre"))
    assert "despidos" not in key
    assert len(key) == 64
