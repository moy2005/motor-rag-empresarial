"""Cuántas preguntas se hicieron cada día, sin ver ninguna (ADR 0027)."""

from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from django.db import connection

from motor_rag.access.api import acting_as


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
