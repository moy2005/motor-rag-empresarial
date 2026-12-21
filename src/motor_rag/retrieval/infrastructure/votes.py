"""Votos de la búsqueda por día para el panel de calidad, sin ver ninguno (ADR 0028)."""

from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from django.db import connection

from motor_rag.access.api import acting_as


@dataclass(frozen=True, slots=True)
class SearchVotesDay:
    day: date  # día UTC, como la cuota de Cloudflare
    helpful: bool
    votes: int


def search_votes_by_day(user_id: UUID, since: datetime) -> list[SearchVotesDay]:
    """Vacío si `user_id` no administra la plataforma: la base aplica la regla por su cuenta."""
    with acting_as(user_id), connection.cursor() as cursor:
        cursor.execute("SELECT day, helpful, votes FROM search_votes_by_day(%s)", [since])
        rows = cursor.fetchall()
    return [SearchVotesDay(day, helpful, int(votes)) for day, helpful, votes in rows]
