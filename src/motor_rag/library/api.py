"""Interfaz pública del módulo. Otros módulos solo importan desde aquí."""

from motor_rag.library.domain.documents import VersionStatus
from motor_rag.library.domain.files import FileKind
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
    "ingestion_requested",
    "mark_version",
    "open_version_file",
    "publish_version",
    "version_file",
    "version_file_exists",
]
