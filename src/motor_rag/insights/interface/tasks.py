"""Tareas de Celery de los paneles. Solo traducen: la lógica está en `application/`."""

from uuid import UUID

from celery import shared_task
from django.utils import timezone

from motor_rag.insights.application.retraining import fail, retrain
from motor_rag.shared.infrastructure.worker_role import as_worker

RETRAIN_TASK = "insights.retrain_abstention"


@shared_task(name=RETRAIN_TASK)
def retrain_abstention(training_id: str) -> str:
    """Reentrena la neurona con los votos (ADR 0031). Si algo falla, queda como fallido."""
    try:
        return retrain(UUID(training_id), timezone.now, worker=as_worker)
    except Exception:
        fail(UUID(training_id), timezone.now(), worker=as_worker)
        raise
