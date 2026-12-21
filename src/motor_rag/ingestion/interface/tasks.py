"""Tareas de Celery. Solo traducen: la lógica está en `application/pipeline.py`."""

from uuid import UUID

from celery import shared_task
from django.db import InterfaceError, OperationalError
from django.utils import timezone

from motor_rag.ai.api import AIUnavailableError
from motor_rag.ingestion.application.pipeline import recover_stalled
from motor_rag.ingestion.domain.jobs import ErrorCode
from motor_rag.ingestion.infrastructure.wiring import dispatcher, jobs, pipeline, retry_now
from motor_rag.ingestion.infrastructure.worker_role import as_worker

# Fallas de red, de la base o de la IA: vale la pena reintentar. Un archivo dañado no.
TRANSIENT = (OperationalError, InterfaceError, ConnectionError, TimeoutError, AIUnavailableError)


@shared_task(
    name="ingestion.run",
    autoretry_for=TRANSIENT,
    retry_backoff=5,
    retry_backoff_max=300,
    retry_jitter=True,
    max_retries=5,
)
def run_job(job_id: str) -> str | None:
    stage = pipeline().run(UUID(job_id))
    return stage.value if stage else None


@shared_task(name="ingestion.recover")
def recover() -> int:
    return len(
        recover_stalled(jobs=jobs, dispatcher=dispatcher(), worker=as_worker, clock=timezone.now)
    )


@shared_task(name="ingestion.retry_failed", autoretry_for=TRANSIENT, max_retries=3)
def retry_failed(code: str, requested_by: str) -> int:
    """Lo pide quien administra desde el panel de operación (ADR 0029)."""
    return len(retry_now(ErrorCode(code), UUID(requested_by)))
