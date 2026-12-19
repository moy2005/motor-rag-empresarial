"""Lo que el chat necesita de afuera."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from motor_rag.chat.domain.conversation import ConversationSummary, Mode, Role, Status
from motor_rag.chat.domain.feedback import Vote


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
    mode: Mode | None = None
    reply_to: UUID | None = None  # la pregunta que responde
    search_text: str = ""  # una pregunta de seguimiento, ya completa
    department_ids: frozenset[UUID] = frozenset()  # solo preguntas; vacío: en todos
    vote: Vote | None = None


@dataclass(frozen=True, slots=True)
class WritingJob:
    """Lo que hace falta para escribir una respuesta pedida."""

    question_id: UUID
    question: str  # completa, si era de seguimiento
    again: bool  # ya había otra versión
    department_ids: frozenset[UUID] = frozenset()  # vacío: en todos


@dataclass(frozen=True, slots=True)
class NewRun:
    """Cómo se generó una respuesta escrita. Sin contenido."""

    call_id: UUID
    prompt: str
    finish_reason: str
    first_text_ms: int | None
    duration_ms: int


@dataclass(frozen=True, slots=True)
class SearchTrace:
    """Con qué señales se encontró una respuesta. Solo números."""

    embedding_model: str
    signals: dict[str, float | int | bool]


class SourceGoneError(Exception):
    """Una fuente dejó de ser legible mientras se escribía la respuesta."""


class WritingStore(Protocol):
    """Lo que hace falta para escribir una respuesta."""

    def writing_now(self, user_id: UUID, since: datetime) -> tuple[UUID, UUID] | None:
        """La respuesta en curso de esa persona, desde `since`: mensaje y pregunta."""
        ...

    def request_written(self, question_id: UUID) -> UUID | None:
        """Crea la respuesta pendiente. None si la pregunta no existe o es de otra persona."""
        ...

    def claim_written(self, message_id: UUID, since: datetime) -> WritingJob | None:
        """La toma quien llega primero, si sigue pendiente y se pidió después de `since`."""
        ...

    def finish_written(
        self,
        message_id: UUID,
        status: Status,
        text: str,
        citations: Sequence[NewCitation],
        run: NewRun | None,
    ) -> None:
        """Lanza `SourceGoneError` si la persona ya no puede leer un fragmento citado."""
        ...


class ConversationStore(WritingStore, Protocol):
    """Todo corre dentro de `acting_as`: la base solo deja ver las conversaciones propias."""

    def start(self, user_id: UUID, title: str) -> UUID: ...

    def title(self, conversation_id: UUID) -> str | None:
        """None si no existe o es de otra persona."""
        ...

    def add_question(
        self, conversation_id: UUID, text: str, department_ids: frozenset[UUID]
    ) -> UUID: ...

    def previous_questions(self, question_id: UUID, limit: int) -> list[str]:
        """Las anteriores de esa conversación, completas, de la más vieja a la más nueva."""
        ...

    def understand(self, question_id: UUID, search_text: str) -> None:
        """Guarda la pregunta de seguimiento ya completa."""
        ...

    def add_answer(
        self,
        question_id: UUID,
        status: Status,
        mode: Mode,
        citations: Sequence[NewCitation],
        trace: SearchTrace | None,
    ) -> UUID: ...

    def votable(self, message_id: UUID) -> UUID | None:
        """La conversación de una respuesta propia que trae algo que valorar, o None."""
        ...

    def vote(self, message_id: UUID, vote: Vote) -> Vote:
        """Cómo quedó. La última opinión reemplaza a la anterior, pero repetir «No» sin motivo
        conserva el que ya había."""
        ...

    def recent(self, user_id: UUID, limit: int) -> list[ConversationSummary]: ...

    def messages(self, conversation_id: UUID) -> list[StoredMessage]: ...

    def citation(self, message_id: UUID, marker: int) -> tuple[UUID, StoredCitation] | None:
        """La cita y su conversación. None si no existe o es de otra persona."""
        ...


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]:
        """Un vector por texto. Lanza `AIError` si la IA no responde."""
        ...
