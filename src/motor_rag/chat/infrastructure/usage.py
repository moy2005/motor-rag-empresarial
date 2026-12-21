"""Cifras por día para los paneles de uso y calidad, sin ver nada (ADR 0027 y 0028)."""

import json
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from uuid import UUID

from django.db import connection

from motor_rag.access.api import acting_as
from motor_rag.chat.domain.conversation import Mode, Status
from motor_rag.chat.domain.feedback import Reason, unanswerable


@dataclass(frozen=True, slots=True)
class QuestionsDay:
    day: date  # día UTC, como la cuota de Cloudflare
    questions: int
    people: int  # personas distintas que preguntaron ese día


def questions_by_day(user_id: UUID, since: datetime) -> list[QuestionsDay]:
    """Vacío si `user_id` no administra la plataforma: la base aplica la regla por su cuenta."""
    with acting_as(user_id), connection.cursor() as cursor:
        cursor.execute("SELECT day, questions, people FROM chat_questions_by_day(%s)", [since])
        rows = cursor.fetchall()
    return [QuestionsDay(day, int(questions), int(people)) for day, questions, people in rows]


@dataclass(frozen=True, slots=True)
class AnswersDay:
    day: date
    mode: Mode
    status: Status
    answers: int


@dataclass(frozen=True, slots=True)
class VotesDay:
    """Votos de las respuestas de un día (el de la respuesta, no el del voto)."""

    day: date
    mode: Mode
    helpful: bool
    reason: Reason | None
    votes: int
    commented: int  # cuántos traen comentario; el comentario nunca sale de la base


def answers_by_day(user_id: UUID, since: datetime) -> list[AnswersDay]:
    """Vacío si `user_id` no administra la plataforma."""
    rows = _call("chat_answers_by_day", user_id, since)
    return [AnswersDay(day, Mode(mode), Status(status), int(n)) for day, mode, status, n in rows]


def votes_by_day(user_id: UUID, since: datetime) -> list[VotesDay]:
    """Vacío si `user_id` no administra la plataforma."""
    return [
        VotesDay(day, Mode(mode), helpful, Reason(reason) if reason else None, int(n), int(c))
        for day, mode, helpful, reason, n, c in _call("chat_votes_by_day", user_id, since)
    ]


def _call(function: str, user_id: UUID, since: datetime) -> list[tuple[Any, ...]]:
    with acting_as(user_id), connection.cursor() as cursor:
        cursor.execute(f"SELECT * FROM {function}(%s)", [since])  # noqa: S608 (nombre fijo)
        return list(cursor.fetchall())


def vote_examples(embedding_model: str, limit: int) -> list[tuple[dict[str, Any], bool]]:
    """Señales de búsqueda y lo que enseña el voto de las respuestas con frases del documento
    más recientes, de todas las personas (ADR 0031). Ni la pregunta, ni el comentario, ni quién
    votó. Corre con el rol del worker, que omite RLS."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT r.signals, f.helpful, f.reason FROM feedback f"
            " JOIN retrieval_run r ON r.message_id = f.message_id"
            " WHERE r.embedding_model = %s ORDER BY f.message_id DESC LIMIT %s",
            [embedding_model, limit],
        )
        rows = cursor.fetchall()
    examples = []
    for signals, helpful, reason in rows:
        label = unanswerable(bool(helpful), Reason(reason) if reason else None)
        if label is not None:
            # Django entrega jsonb como texto en consultas directas.
            examples.append((json.loads(signals), label))
    return examples
