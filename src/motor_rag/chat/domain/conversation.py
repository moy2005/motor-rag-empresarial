"""Conversaciones: preguntas de una persona y lo que se le respondió."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from motor_rag.shared.domain.errors import DomainError

TITLE_LENGTH = 80


class Role(StrEnum):
    PERSON = "person"
    ASSISTANT = "assistant"


class Status(StrEnum):
    """Cómo terminó una respuesta."""

    ANSWERED = "answered"
    UNCLEAR = "unclear"  # hay pasajes, pero ninguno responde con claridad (ADR 0020)
    NO_EVIDENCE = "no_evidence"  # no hay nada que la persona pueda leer sobre esto


class Mode(StrEnum):
    EXTRACTIVE = "extractive"  # frases de los documentos, sin generar texto (ADR 0021)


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


@dataclass(frozen=True, slots=True)
class Exchange:
    question_id: UUID
    question: str
    asked_at: datetime
    answer: Answer | None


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
