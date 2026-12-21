"""Con qué modelo de vectores busca la plataforma y con cuál se prepara el cambio (ADR 0032).

Cada búsqueda pregunta cuál es el activo: el cambio aplica en todos los procesos sin reiniciar.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from django.db import connection, transaction
from django.db.models import QuerySet

from motor_rag.ai.api import EmbeddingModel as AIModel
from motor_rag.ai.api import embedding_choices
from motor_rag.ingestion.infrastructure.models import EmbeddingModel

# Un número cualquiera, distinto de los otros candados de la base.
_REFILL_LOCK = 7_031_032


@dataclass(frozen=True, slots=True)
class Coverage:
    """Cuántos fragmentos vigentes ya tienen vector de un modelo."""

    done: int
    total: int

    @property
    def complete(self) -> bool:
        return self.done >= self.total

    @property
    def percent(self) -> int:
        """Hacia abajo: nunca dice 100 % si falta uno."""
        return 100 if self.total == 0 else self.done * 100 // self.total


class SwitchError(Exception):
    """No hay candidato, o todavía le faltan vectores."""


def _choice(name: str | None) -> AIModel | None:
    return next((m for m in embedding_choices() if m.name == name), None)


def _rows() -> QuerySet[EmbeddingModel]:
    return EmbeddingModel.objects.filter(provider=embedding_choices()[0].provider)


def active_embedding_model() -> AIModel:
    """El marcado como activo para el proveedor configurado; si ninguno, el de siempre."""
    name = _rows().filter(is_active=True).values_list("name", flat=True).first()
    return _choice(name) or embedding_choices()[0]


def candidate_embedding_model() -> AIModel | None:
    return _choice(_rows().filter(is_candidate=True).values_list("name", flat=True).first())


def set_candidate(model: AIModel | None) -> None:
    """`None` deja de prepararlo. Los vectores que ya tenía se conservan: retomarlo es barato."""
    with transaction.atomic():
        _rows().filter(is_candidate=True).update(is_candidate=False)
        if model is None:
            return
        if model == active_embedding_model() or model not in embedding_choices():
            raise SwitchError("ese modelo no puede prepararse")
        row, _ = EmbeddingModel.objects.get_or_create(
            provider=model.provider, name=model.name, defaults={"dimensions": model.dimensions}
        )
        row.is_candidate = True
        row.save(update_fields=["is_candidate"])


def coverage(model: AIModel) -> Coverage:
    """Por la función de la base: solo responde a quien administra la plataforma."""
    row_id = (
        EmbeddingModel.objects.filter(provider=model.provider, name=model.name)
        .values_list("id", flat=True)
        .first()
    )
    with connection.cursor() as cursor:
        cursor.execute("SELECT done, total FROM ingestion_embedding_coverage(%s)", [row_id])
        done, total = cursor.fetchone()
    return Coverage(done, total)


def activate_candidate() -> tuple[AIModel, AIModel]:
    """El candidato pasa a ser el activo en una sola transacción. Devuelve (anterior, nuevo)."""
    with transaction.atomic():
        rows = list(_rows().select_for_update().order_by("id"))
        candidate = next((r for r in rows if r.is_candidate), None)
        new = _choice(candidate.name) if candidate else None
        if candidate is None or new is None or not coverage(new).complete:
            raise SwitchError("el candidato no está listo")
        old = active_embedding_model()
        _rows().filter(is_active=True).update(is_active=False)
        candidate.is_active, candidate.is_candidate = True, False
        candidate.save(update_fields=["is_active", "is_candidate"])
    return old, new


@contextmanager
def refill_lock() -> Iterator[bool]:
    """Un solo relleno a la vez, aunque haya varios workers: dos gastarían doble."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [_REFILL_LOCK])
        (taken,) = cursor.fetchone()
    try:
        yield taken
    finally:
        if taken:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s)", [_REFILL_LOCK])
