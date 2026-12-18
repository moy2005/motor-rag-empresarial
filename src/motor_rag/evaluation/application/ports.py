"""Lo que la evaluación necesita de los demás módulos para cargar el corpus."""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from motor_rag.evaluation.domain.corpus import SourceDocument
from motor_rag.evaluation.domain.metrics import Hit


class CorpusTarget(Protocol):
    def department(self, name: str, slug: str) -> tuple[UUID, bool]:
        """El departamento y si se acaba de crear."""
        ...

    def person(self, email: str, name: str) -> UUID: ...

    def role(self, user_id: UUID, department_id: UUID, role: str) -> None: ...

    def upload(
        self, user_id: UUID, department_id: UUID, document: SourceDocument, data: bytes
    ) -> UUID: ...

    def share(self, user_id: UUID, document_id: UUID, email: str) -> None: ...


@dataclass(frozen=True, slots=True)
class Found:
    """Lo que la búsqueda devolvió a una pregunta, ya traducido a códigos del corpus."""

    hits: tuple[Hit, ...]
    signals: dict[str, float | int | bool]
    milliseconds: float
    degradation: str | None  # «ai_quota» o «ai_unavailable» si faltó la IA
    no_clear_answer: bool = False  # la búsqueda cree que nada responde (ADR 0020)


class Searcher(Protocol):
    def ask(self, email: str, text: str, *, limit: int) -> Found: ...
