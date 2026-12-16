"""La biblioteca avisa que hay una versión nueva; aquí se crea su trabajo (ADR 0015)."""

from typing import Any
from uuid import UUID

from django.dispatch import receiver

from motor_rag.ingestion.application.pipeline import request_ingestion
from motor_rag.ingestion.infrastructure.wiring import dispatcher, jobs
from motor_rag.library.api import ingestion_requested


@receiver(ingestion_requested, dispatch_uid="ingestion.request")
def on_ingestion_requested(
    sender: Any,  # noqa: ARG001 (firma de Django)
    *,
    version_id: UUID,
    requested_by: UUID,
    **kwargs: Any,  # noqa: ARG001
) -> None:
    request_ingestion(version_id, requested_by, jobs=jobs, dispatcher=dispatcher())
