"""Lo que la evaluación necesita de los demás módulos para cargar el corpus."""

from typing import Protocol
from uuid import UUID

from motor_rag.evaluation.domain.corpus import SourceDocument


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
