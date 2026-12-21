"""Votos de la búsqueda por día para el panel de calidad, sin ver ninguno (ADR 0028)."""

import json
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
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


def search_vote_examples(embedding_model: str, limit: int) -> list[tuple[dict[str, Any], bool]]:
    """Señales y «¿te sirvió?» de los votos más recientes con ese modelo de vectores, de todas
    las personas (ADR 0031). Sin quién votó. Corre con el rol del worker, que omite RLS."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT signals, helpful FROM search_feedback WHERE embedding_model = %s"
            " ORDER BY id DESC LIMIT %s",
            [embedding_model, limit],
        )
        # Django entrega jsonb como texto en consultas directas.
        return [(json.loads(signals), bool(helpful)) for signals, helpful in cursor.fetchall()]
