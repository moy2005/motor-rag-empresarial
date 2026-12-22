"""Interfaz pública del módulo. Otros módulos solo importan desde aquí."""

import tempfile
from pathlib import Path
from uuid import UUID

from django.utils import timezone

from motor_rag.access.api import (
    AccessScope,
    ReadFilter,
    Visibility,
    acting_as,
    active_person_by_email,
    scope_for,
)
from motor_rag.library.application.documents import can_see, grant_access
from motor_rag.library.application.ports import IncomingFile
from motor_rag.library.application.upload import upload_document
from motor_rag.library.domain.documents import VersionStatus
from motor_rag.library.domain.files import FileKind
from motor_rag.library.infrastructure.inspection import ContentInspector
from motor_rag.library.infrastructure.repository import (
    DjangoLibrary,
    is_readable,
    readable_versions_sql,
)
from motor_rag.library.infrastructure.signals import ingestion_requested
from motor_rag.library.infrastructure.storage import key_for
from motor_rag.library.infrastructure.versions import (
    VersionFile,
    mark_version,
    open_version_file,
    publish_version,
    published_versions,
    read_derived,
    retryable_versions,
    save_derived,
    version_file,
    version_file_exists,
)
from motor_rag.library.infrastructure.wiring import (
    ingestion_queue,
    storage,
    upload_limits,
    virus_scanner,
)

__all__ = [
    "FileKind",
    "VersionFile",
    "VersionStatus",
    "add_document",
    "can_see_document",
    "ingestion_requested",
    "mark_version",
    "open_version_file",
    "publish_version",
    "published_versions",
    "read_derived",
    "readable_version_file",
    "readable_versions_sql",
    "retryable_versions",
    "save_derived",
    "share_with_person",
    "version_file",
    "version_file_exists",
]


def can_see_document(actor: AccessScope, document_id: UUID) -> bool:
    """Si la persona ve el documento en la lista. Llamar dentro de `acting_as`."""
    return can_see(actor, document_id, library=DjangoLibrary(), now=timezone.now())


def readable_version_file(read: ReadFilter, version_id: UUID) -> VersionFile | None:
    """El archivo de una versión vigente que `read` puede leer. Llamar dentro de `acting_as`."""
    return version_file(version_id) if is_readable(read, version_id) else None


def add_document(
    user_id: UUID,
    *,
    department_id: UUID,
    title: str,
    visibility: Visibility,
    filename: str,
    data: bytes,
) -> UUID:
    """Sube un archivo como lo haría esa persona desde la pantalla, con sus mismos permisos.

    Para cargar datos de prueba; la ingesta empieza como con cualquier subida.
    """
    actor = scope_for(user_id)
    with tempfile.TemporaryDirectory(prefix="docta-") as folder:
        path = Path(folder) / "archivo"
        path.write_bytes(data)
        incoming = IncomingFile(filename=filename, path=path, size_bytes=len(data))
        with acting_as(user_id):
            document = upload_document(
                actor,
                department_id=department_id,
                title=title,
                visibility=visibility,
                incoming=incoming,
                limits=upload_limits(),
                now=timezone.now(),
                ip="",
                inspector=ContentInspector(),
                scanner=virus_scanner(),
                storage=storage(),
                library=DjangoLibrary(),
                key_for=key_for,
                queue=ingestion_queue(),
            )
    return document.id


def share_with_person(user_id: UUID, document_id: UUID, email: str) -> None:
    """Comparte sin fecha de fin, como lo haría esa persona; debe poder administrar el documento."""
    with acting_as(user_id):
        grant_access(
            scope_for(user_id),
            document_id,
            email=email,
            department_id=None,
            expires_on=None,
            now=timezone.now(),
            zone=timezone.get_current_timezone(),
            ip="",
            library=DjangoLibrary(),
            find_person=active_person_by_email,
            department_exists=lambda _: False,
        )
