"""Interfaz pública del módulo. Otros módulos solo importan desde aquí."""

from uuid import UUID

from django.utils import timezone

from motor_rag.access.api import AccessScope
from motor_rag.library.application.documents import can_see
from motor_rag.library.domain.documents import VersionStatus
from motor_rag.library.domain.files import FileKind
from motor_rag.library.infrastructure.repository import DjangoLibrary
from motor_rag.library.infrastructure.signals import ingestion_requested
from motor_rag.library.infrastructure.versions import (
    VersionFile,
    mark_version,
    open_version_file,
    publish_version,
    version_file,
    version_file_exists,
)

__all__ = [
    "FileKind",
    "VersionFile",
    "VersionStatus",
    "can_see_document",
    "ingestion_requested",
    "mark_version",
    "open_version_file",
    "publish_version",
    "version_file",
    "version_file_exists",
]


def can_see_document(actor: AccessScope, document_id: UUID) -> bool:
    """Si la persona ve el documento en la lista. Llamar dentro de `acting_as`."""
    return can_see(actor, document_id, library=DjangoLibrary(), now=timezone.now())
