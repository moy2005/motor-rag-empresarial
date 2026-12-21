"""Pesos de la neurona de abstención (ADR 0020 y 0031).

La activa es la última que se activó al reentrenar con los votos. Si nunca se ha activado una,
es la del archivo que escribe `entrenar_abstencion`. Cada búsqueda pregunta cuál es (una consulta
por índice) y los pesos se leen una sola vez por versión.
"""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any
from uuid import UUID

from django.db import connection

from motor_rag.retrieval.domain.abstention import AbstentionModel
from motor_rag.retrieval.domain.training import Example, Validation
from motor_rag.retrieval.infrastructure.models import AbstentionTraining

WEIGHTS = Path(__file__).with_name("abstencion.json")
# Las señales de la línea base, solo números: con ellas se compara cada reentrenamiento.
EXAMPLES = Path(__file__).with_name("abstencion-ejemplos.json")
# Un reentrenamiento que no termina en este tiempo se da por perdido y se puede pedir otro.
STALE_AFTER = timedelta(minutes=30)

Outcome = AbstentionTraining.Outcome


def abstention_model() -> AbstentionModel | None:
    """None si no hay pesos: la búsqueda nunca se abstiene."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT id FROM abstention_training WHERE outcome = %s ORDER BY created_at DESC"
            " LIMIT 1",
            [Outcome.ACTIVATED.value],
        )
        row = cursor.fetchone()
    return _trained(row[0]) if row else shipped_model()


@cache
def _trained(training_id: UUID) -> AbstentionModel:
    weights = AbstentionTraining.objects.values_list("weights", flat=True).get(id=training_id)
    return AbstentionModel.from_dict(weights or {})


@cache
def shipped_model() -> AbstentionModel | None:
    """La del archivo del repositorio, entrenada con la evaluación."""
    try:
        data = json.loads(WEIGHTS.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    return AbstentionModel.from_dict(data["modelo"])


def baseline_examples(embedding_model: str) -> list[Example]:
    """Las de la evaluación, si se midieron con ese modelo de vectores; si no, ninguna."""
    try:
        data = json.loads(EXAMPLES.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    if data.get("modelo_de_vectores") != embedding_model:
        return []
    return [Example(row["senales"], bool(row["sin_respuesta"])) for row in data["ejemplos"]]


def start_training(user_id: UUID, embedding_model: str, now: datetime) -> UUID | None:
    """None si ya hay uno en curso."""
    running = AbstentionTraining.objects.select_for_update().filter(
        outcome=Outcome.RUNNING, created_at__gt=now - STALE_AFTER
    )
    if running.exists():
        return None
    training = AbstentionTraining.objects.create(
        requested_by_id=user_id, embedding_model=embedding_model
    )
    return training.id


def training_model(training_id: UUID) -> str | None:
    """El modelo de vectores de un reentrenamiento en curso; None si ya terminó o no existe."""
    return (
        AbstentionTraining.objects.filter(id=training_id, outcome=Outcome.RUNNING)
        .values_list("embedding_model", flat=True)
        .first()
    )


def finish_training(
    training_id: UUID,
    outcome: str,
    now: datetime,
    *,
    baseline: int = 0,
    votes: int = 0,
    validation: Validation | None = None,
    current_auc: float | None = None,
    weights: AbstentionModel | None = None,
) -> None:
    AbstentionTraining.objects.filter(id=training_id, outcome=Outcome.RUNNING).update(
        outcome=Outcome(outcome).value,
        baseline_examples=baseline,
        vote_examples=votes,
        validation=_validation(validation),
        current_auc=current_auc,
        weights=weights.to_dict() if weights else None,
        finished_at=now,
    )


def _validation(validation: Validation | None) -> dict[str, Any] | None:
    if validation is None:
        return None
    return {
        "caught": validation.caught,
        "unanswerable": validation.unanswerable,
        "false_alarms": validation.false_alarms,
        "answerable": validation.answerable,
        "auc": round(validation.auc, 4),
    }


@dataclass(frozen=True, slots=True)
class TrainingSummary:
    """Un reentrenamiento, en cifras, para el panel de calidad."""

    created_at: datetime
    outcome: str
    baseline: int
    votes: int
    auc: float | None  # de la nueva, con ejemplos que no vio
    current_auc: float | None  # de la que estaba, con los mismos ejemplos


def recent_trainings(limit: int = 5) -> list[TrainingSummary]:
    rows = AbstentionTraining.objects.order_by("-created_at")[:limit]
    return [
        TrainingSummary(
            row.created_at,
            row.outcome,
            row.baseline_examples,
            row.vote_examples,
            (row.validation or {}).get("auc"),
            row.current_auc,
        )
        for row in rows
    ]


def trained_since() -> datetime | None:
    """Desde cuándo la búsqueda usa una neurona reentrenada con votos; None si usa la del
    archivo."""
    return (
        AbstentionTraining.objects.filter(outcome=Outcome.ACTIVATED)
        .order_by("-created_at")
        .values_list("finished_at", flat=True)
        .first()
    )
