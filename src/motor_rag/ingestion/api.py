"""Interfaz pública del módulo. Otros módulos solo importan desde aquí."""

from uuid import UUID

from django.db import transaction

from motor_rag.access.api import DocumentAccessPolicy, acting_as, scope_for
from motor_rag.audit.api import record_event
from motor_rag.identity.api import PlatformRole, platform_role_of
from motor_rag.ingestion.application.viewer import PageImageUnavailableError, PageView
from motor_rag.ingestion.application.viewer import view_page as _view_page
from motor_rag.ingestion.domain.highlight import Area
from motor_rag.ingestion.domain.jobs import RETRYABLE, STAGE_LABELS, ErrorCode, Stage
from motor_rag.ingestion.infrastructure.operations import (
    Failures,
    OpenJobs,
    QueueStatus,
    failures,
    open_jobs,
    queue_status,
)
from motor_rag.ingestion.infrastructure.page_images import StoredPageImages, renderer
from motor_rag.ingestion.infrastructure.page_reader import DjangoPageReader
from motor_rag.ingestion.infrastructure.wiring import request_retry
from motor_rag.library.api import readable_version_file
from motor_rag.shared.domain.errors import NotFoundError

__all__ = [
    "RETRYABLE",
    "STAGE_LABELS",
    "Area",
    "ErrorCode",
    "Failures",
    "OpenJobs",
    "PageImageUnavailableError",
    "PageView",
    "QueueStatus",
    "Stage",
    "failures",
    "open_jobs",
    "page_image",
    "queue_status",
    "retry_failed",
    "view_page",
]

RETRY_REQUESTED = "ingestion.retry_requested"


def retry_failed(user_id: UUID, code: ErrorCode, *, versions: int, ip: str) -> None:
    """Quien administra pide reintentar todas las versiones que siguen fallidas por `code`
    (ADR 0029). Lo hace el worker; aquí queda en la bitácora. `versions` es cuántas veía."""
    if platform_role_of(user_id) is not PlatformRole.ADMIN or code not in RETRYABLE:
        raise NotFoundError
    with transaction.atomic():
        record_event(
            RETRY_REQUESTED,
            actor_id=user_id,
            object_type="ingestion_error",
            object_id=code.value,
            metadata={"versions": versions},
            ip=ip,
        )
        request_retry(code, user_id)


def view_page(
    user_id: UUID, version_id: UUID, *, chunk_id: UUID, passage: str, number: int | None = None
) -> PageView | None:
    """Una página con la frase marcada, si esa persona puede leer la versión y es la vigente."""
    with acting_as(user_id):
        read = DocumentAccessPolicy.read_filter(scope_for(user_id))
        return _view_page(
            DjangoPageReader(),
            read,
            version_id,
            chunk_id=chunk_id,
            passage=passage,
            number=number,
        )


def page_image(user_id: UUID, version_id: UUID, number: int) -> bytes | None:
    """PNG de una página. None si esa persona no la puede leer o no existe.

    Lanza `PageImageUnavailableError` si no se pudo dibujar. Dibujar tarda: va después de
    comprobar el permiso y fuera de la transacción.
    """
    with acting_as(user_id):
        read = DocumentAccessPolicy.read_filter(scope_for(user_id))
        page = DjangoPageReader().page(read, version_id, number)
        file = readable_version_file(read, version_id)
    if page is None or file is None:
        return None
    if not page.width or not page.height:
        raise PageImageUnavailableError
    return StoredPageImages(renderer()).image(file, number)
