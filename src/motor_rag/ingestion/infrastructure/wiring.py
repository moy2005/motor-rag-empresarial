"""Piezas concretas de la ingesta según la configuración."""

from uuid import UUID

from celery import current_app
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from motor_rag.ai.api import Purpose, embedding_provider
from motor_rag.ingestion.application.pipeline import Pipeline, retry_failed
from motor_rag.ingestion.application.ports import Dispatcher, Extractor
from motor_rag.ingestion.domain.chunking import default_profile
from motor_rag.ingestion.domain.jobs import ErrorCode
from motor_rag.ingestion.infrastructure.extractors import LocalExtractor
from motor_rag.ingestion.infrastructure.remote_extractor import RemoteExtractor
from motor_rag.ingestion.infrastructure.repository import (
    DjangoChunkStore,
    DjangoJobStore,
    DjangoPageStore,
    DjangoVectorStore,
)
from motor_rag.ingestion.infrastructure.tokens import token_counter
from motor_rag.ingestion.infrastructure.versions import LibraryVersions
from motor_rag.ingestion.infrastructure.worker_role import as_worker

RUN_TASK = "ingestion.run"
RETRY_TASK = "ingestion.retry_failed"
jobs = DjangoJobStore()


def extractor() -> Extractor:
    """Con `EXTRACTOR_URL`, el contenedor aislado (ADR 0017); si no, en el mismo proceso."""
    if settings.EXTRACTOR_URL:
        return RemoteExtractor(settings.EXTRACTOR_URL)
    return LocalExtractor.with_installed_tools()


def pipeline() -> Pipeline:
    return Pipeline(
        jobs=jobs,
        pages=DjangoPageStore(),
        chunks=DjangoChunkStore(),
        versions=LibraryVersions(),
        extractor=extractor(),
        counter=token_counter(),
        profile=default_profile(),
        vectors=DjangoVectorStore(),
        embedder=embedding_provider(Purpose.INGESTION),
        worker=as_worker,
        clock=timezone.now,
    )


class CeleryDispatcher:
    """Manda el id a la cola cuando la transacción se confirma: si no se confirma, no hay
    mensaje; si el mensaje se pierde, la recuperación periódica lo vuelve a mandar."""

    def enqueue(self, job_id: UUID) -> None:
        # Por nombre: la tarea vive en `interface/`, una capa arriba de esta.
        transaction.on_commit(lambda: current_app.send_task(RUN_TASK, args=[str(job_id)]))


class InlineDispatcher:
    """Solo pruebas: procesa en el momento, dentro de la transacción de la prueba."""

    def enqueue(self, job_id: UUID) -> None:
        pipeline().run(job_id)


class ManualDispatcher:
    """Solo pruebas: deja el trabajo en cola para correrlo a mano."""

    def enqueue(self, job_id: UUID) -> None:  # noqa: ARG002 (firma del puerto)
        return None


def dispatcher() -> Dispatcher:
    if settings.INGESTION_DISPATCHER == "inline":
        return InlineDispatcher()
    if settings.INGESTION_DISPATCHER == "manual":
        return ManualDispatcher()
    return CeleryDispatcher()


def request_retry(code: ErrorCode, requested_by: UUID) -> None:
    """Lo hace el worker, que tiene los permisos para reabrir versiones (ADR 0029). Se manda
    cuando la transacción se confirma; en pruebas, se hace en el momento."""
    if settings.INGESTION_DISPATCHER == "celery":
        transaction.on_commit(
            lambda: current_app.send_task(RETRY_TASK, args=[code.value, str(requested_by)])
        )
        return
    retry_now(code, requested_by)


def retry_now(code: ErrorCode, requested_by: UUID) -> list[UUID]:
    return retry_failed(
        code,
        requested_by,
        jobs=jobs,
        versions=LibraryVersions(),
        dispatcher=dispatcher(),
        worker=as_worker,
    )
