"""Lo que el chat necesita de afuera."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from motor_rag.chat.domain.conversation import ConversationSummary, Mode, Role, Status


@dataclass(frozen=True, slots=True)
class NewCitation:
    marker: int
    chunk_id: UUID
    start: int
    end: int
    score: float


@dataclass(frozen=True, slots=True)
class StoredCitation:
    marker: int
    chunk_id: UUID | None  # None si el fragmento se borró con su versión
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class StoredMessage:
    id: UUID
    role: Role
    content: str
    status: Status | None
    created_at: datetime
    citations: tuple[StoredCitation, ...]


class ConversationStore(Protocol):
    """Todo corre dentro de `acting_as`: la base solo deja ver las conversaciones propias."""

    def start(self, user_id: UUID, title: str) -> UUID: ...

    def title(self, conversation_id: UUID) -> str | None:
        """None si no existe o es de otra persona."""
        ...

    def add_question(self, conversation_id: UUID, text: str) -> UUID: ...

    def add_answer(
        self,
        conversation_id: UUID,
        status: Status,
        mode: Mode,
        citations: Sequence[NewCitation],
    ) -> UUID: ...

    def recent(self, user_id: UUID, limit: int) -> list[ConversationSummary]: ...

    def messages(self, conversation_id: UUID) -> list[StoredMessage]: ...

    def citation(self, message_id: UUID, marker: int) -> tuple[UUID, StoredCitation] | None:
        """La cita y su conversación. None si no existe o es de otra persona."""
        ...


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]:
        """Un vector por texto. Lanza `AIError` si la IA no responde."""
        ...
