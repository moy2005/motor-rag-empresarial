"""Avance de la ingesta de un documento, para mostrarlo en vivo."""

from collections.abc import Callable
from uuid import UUID

from motor_rag.access.api import AccessScope
from motor_rag.ingestion.application.ports import ProgressReader
from motor_rag.ingestion.domain.jobs import JobProgress


def document_progress(
    actor: AccessScope,
    document_id: UUID,
    *,
    can_see: Callable[[AccessScope, UUID], bool],
    jobs: ProgressReader,
) -> list[JobProgress] | None:
    """None si la persona no ve el documento en la lista: lo mismo que si no existiera.
    Lista vacía si no queda ninguna versión procesándose."""
    if not can_see(actor, document_id):
        return None
    return jobs.open_for_document(document_id)
