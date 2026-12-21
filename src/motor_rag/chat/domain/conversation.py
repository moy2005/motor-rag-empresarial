"""Conversaciones: preguntas de una persona y lo que se le respondió."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

from motor_rag.chat.domain.feedback import Vote
from motor_rag.chat.domain.written import Block
from motor_rag.shared.domain.errors import ConflictError, DomainError

TITLE_LENGTH = 80


class Role(StrEnum):
    PERSON = "person"
    ASSISTANT = "assistant"


class Status(StrEnum):
    """Cómo terminó una respuesta."""

    ANSWERED = "answered"
    UNCLEAR = "unclear"  # hay pasajes, pero ninguno responde con claridad (ADR 0020)
    NO_EVIDENCE = "no_evidence"  # no hay nada que la persona pueda leer sobre esto
    # Solo respuestas escritas por el modelo (ADR 0023).
    PENDING = "pending"  # pedida; empieza cuando la pantalla se conecta
    WRITING = "writing"
    INTERRUPTED = "interrupted"  # la persona la detuvo, o se cortó a la mitad
    UNVERIFIED = "unverified"  # no se pudo comprobar contra los documentos: se descartó
    LIMITED = "limited"  # se acabó el límite del día
    # Los pasajes eran de departamentos que no mandan su texto al modelo (ADR 0030).
    BLOCKED = "blocked"
    FAILED = "failed"  # el modelo no respondió


IN_PROGRESS = frozenset({Status.PENDING, Status.WRITING})
# Las que muestran algo que puede servir o no. Las demás son avisos.
VOTABLE = frozenset({Status.ANSWERED, Status.UNCLEAR})
# Una respuesta tarda segundos. Pasado este tiempo, quien la escribía ya no está.
STALE_AFTER = timedelta(minutes=2)


def seen_status(status: Status, created_at: datetime, now: datetime) -> Status:
    """Una respuesta que quedó a medias hace rato se muestra como interrumpida."""
    if status in IN_PROGRESS and now - created_at > STALE_AFTER:
        return Status.INTERRUPTED
    return status


class Mode(StrEnum):
    EXTRACTIVE = "extractive"  # frases de los documentos, sin generar texto (ADR 0021)
    WRITTEN = "written"  # texto del modelo con citas comprobadas (ADR 0023)


def title_for(question: str) -> str:
    """La primera pregunta da nombre a la conversación, cortada en una palabra completa."""
    text = " ".join(question.split())
    if len(text) <= TITLE_LENGTH:
        return text
    cut = text[: TITLE_LENGTH - 1].rsplit(" ", 1)[0]
    return f"{cut}…"


@dataclass(frozen=True, slots=True)
class Quote:
    """Una frase citada: dónde está y cómo se ve dentro de su párrafo."""

    marker: int
    chunk_id: UUID | None  # None si el fragmento ya no existe
    document_id: UUID | None
    title: str
    pages: tuple[int, ...]
    section: str
    before: str
    text: str
    after: str


@dataclass(frozen=True, slots=True)
class Answer:
    id: UUID
    status: Status
    created_at: datetime
    quotes: tuple[Quote, ...]
    # Alguna fuente ya no se puede leer: se oculta la respuesta completa (PLAN, 5).
    revoked: bool = False
    blocks: tuple[Block, ...] = ()  # el texto del modelo; vacío en la extractiva
    vote: Vote | None = None

    @property
    def votable(self) -> bool:
        return self.status in VOTABLE and not self.revoked

    @property
    def in_progress(self) -> bool:
        return self.status in IN_PROGRESS


@dataclass(frozen=True, slots=True)
class Place:
    """Un departamento al que se limitó una pregunta."""

    id: UUID
    name: str


@dataclass(frozen=True, slots=True)
class Exchange:
    question_id: UUID
    question: str
    asked_at: datetime
    answer: Answer | None
    understood: str = ""  # cómo se entendió una pregunta de seguimiento, si cambió
    written: Answer | None = None
    # Cómo terminó el último intento, si se muestra una versión anterior.
    last_try: Status | None = None
    places: tuple[Place, ...] = ()  # dónde se buscó; vacío: en todos los departamentos


@dataclass(frozen=True, slots=True)
class ConversationSummary:
    id: UUID
    title: str
    created_at: datetime


MAX_QUESTION = 500  # lo mismo que acepta la búsqueda: la pregunta se busca tal cual


class EmptyQuestionError(DomainError):
    code = "empty_question"
    title = "Escribe tu pregunta."


class QuestionTooLongError(DomainError):
    code = "question_too_long"
    title = f"La pregunta puede tener hasta {MAX_QUESTION} caracteres."


def clean_question(raw: str) -> str:
    text = " ".join(raw.split())
    if not text:
        raise EmptyQuestionError
    if len(text) > MAX_QUESTION:
        raise QuestionTooLongError
    return text


class AlreadyWritingError(ConflictError):
    code = "already_writing"
    title = "Ya se está escribiendo otra respuesta. Espera a que termine."


class DailyAnswersSpentError(DomainError):
    code = "daily_answers_spent"
    title = "Se acabaron las respuestas escritas de hoy."
    status = 429
