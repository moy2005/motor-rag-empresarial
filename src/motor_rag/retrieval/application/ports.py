"""Lo que la búsqueda necesita de afuera."""

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from motor_rag.access.api import ReadFilter
from motor_rag.ai.api import EmbeddingModel
from motor_rag.retrieval.domain.fusion import Candidate, Ranked
from motor_rag.retrieval.domain.results import Passage


class VectorMemory(Protocol):
    """Vectores de preguntas ya hechas, para no volver a pedirlos a la IA (ADR 0019)."""

    def recall(self, key: str) -> list[float] | None: ...

    def keep(self, key: str, vector: list[float]) -> None: ...


class ChunkIndex(Protocol):
    """Consultas sobre los fragmentos. Todas reciben el alcance y lo aplican en el SQL;
    RLS lo vuelve a aplicar (ADR 0010)."""

    def semantic(
        self,
        read: ReadFilter,
        model: EmbeddingModel,
        vector: list[float],
        *,
        limit: int,
        department_ids: frozenset[UUID] | None,
    ) -> list[Candidate]: ...

    def lexical(
        self, read: ReadFilter, text: str, *, limit: int, department_ids: frozenset[UUID] | None
    ) -> list[Candidate]: ...

    def codes(
        self,
        read: ReadFilter,
        patterns: Sequence[str],
        *,
        limit: int,
        department_ids: frozenset[UUID] | None,
    ) -> list[Candidate]: ...

    def passages(self, read: ReadFilter, ranked: Sequence[Ranked]) -> list[Passage]:
        """En el mismo orden; omite lo que ya no se puede leer."""
        ...
