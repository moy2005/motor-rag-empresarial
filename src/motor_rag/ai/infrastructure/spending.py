"""Gasto por día, modelo y uso, para los paneles. Solo sumas: `ai_call` no tiene contenido."""

from datetime import UTC, date, datetime

from django.db.models import Count, F, Sum
from django.db.models.functions import Coalesce, TruncDate

from motor_rag.ai.domain.chat import Purpose, Spend
from motor_rag.ai.infrastructure.models import AICall


def daily_spending(since: datetime) -> list[Spend]:
    """Desde `since`, agrupado por día de la cuota (UTC), modelo y uso."""
    rows = (
        AICall.objects.filter(created_at__gte=since)
        .annotate(day=TruncDate("created_at", tzinfo=UTC))
        .values("day", "model", "purpose")
        .annotate(calls=Count("id"), neurons=Sum(Coalesce(F("neurons"), F("reserved"))))
        .order_by("day", "model", "purpose")
    )
    return [
        Spend(
            day=_as_date(row["day"]),
            model=str(row["model"]),
            purpose=Purpose(row["purpose"]),
            calls=int(row["calls"]),
            neurons=float(row["neurons"] or 0.0),
        )
        for row in rows
    ]


def _as_date(value: object) -> date:
    if not isinstance(value, date):
        raise TypeError(value)
    return value
