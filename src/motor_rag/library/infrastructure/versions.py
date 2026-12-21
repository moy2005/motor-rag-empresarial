"""Lo que la ingesta necesita de una versión. Corre con el rol del worker (ADR 0015):
la base no filtra por persona, así que nada de esto se expone a una petición web."""

from collections.abc import Sequence, Set
from dataclasses import dataclass
from typing import BinaryIO
from uuid import UUID

from django.db import transaction

from motor_rag.library.domain.documents import VersionStatus
from motor_rag.library.domain.files import FileKind
from motor_rag.library.infrastructure.models import DocumentVersion
from motor_rag.library.infrastructure.wiring import storage


@dataclass(frozen=True, slots=True)
class VersionFile:
    version_id: UUID
    document_id: UUID
    number: int
    storage_key: str
    kind: FileKind
    page_count: int | None


def version_file(version_id: UUID) -> VersionFile | None:
    """None si la versión ya no existe: el documento se eliminó mientras esperaba."""
    row = DocumentVersion.objects.select_related("file_blob").filter(id=version_id).first()
    if row is None:
        return None
    kind = FileKind.from_mime_type(row.file_blob.mime_type)
    if kind is None:
        return None
    return VersionFile(
        version_id=row.id,
        document_id=row.document_id,
        number=row.version_number,
        storage_key=row.file_blob.storage_key,
        kind=kind,
        page_count=row.file_blob.page_count,
    )


def published_versions(kinds: Set[FileKind]) -> list[tuple[UUID, UUID]]:
    """Cada versión vigente de esos tipos y quién la subió, de la más vieja a la más nueva."""
    rows = DocumentVersion.objects.filter(
        is_active=True, file_blob__mime_type__in=[kind.mime_type for kind in kinds]
    )
    return list(rows.order_by("id").values_list("id", "uploaded_by_id"))


def open_version_file(storage_key: str) -> BinaryIO:
    return storage().open(storage_key)


def read_derived(storage_key: str, name: str) -> bytes | None:
    """Lo que se generó antes a partir de ese archivo, como la imagen de una página."""
    return storage().read_derived(storage_key, name)


def save_derived(storage_key: str, name: str, data: bytes) -> None:
    storage().save_derived(storage_key, name, data)


def version_file_exists(storage_key: str) -> bool:
    return storage().exists(storage_key)


def retryable_versions(version_ids: Sequence[UUID]) -> list[UUID]:
    """Las que siguen fallidas y en un documento sin archivar, en el mismo orden (ADR 0029)."""
    ok = set(
        DocumentVersion.objects.filter(
            id__in=version_ids,
            status=VersionStatus.FAILED.value,
            document__archived_at__isnull=True,
        ).values_list("id", flat=True)
    )
    return [version_id for version_id in version_ids if version_id in ok]


def mark_version(version_id: UUID, status: VersionStatus, detail: str = "") -> None:
    DocumentVersion.objects.filter(id=version_id).exclude(is_active=True).update(
        status=status.value, status_detail=detail[:300]
    )


def publish_version(version_id: UUID) -> bool:
    """Marca la versión como lista y la activa si es la más nueva de las listas.

    Todo en una transacción: el documento nunca se queda sin versión activa. Si una versión
    más nueva terminó antes, esta queda lista pero sin activar. Devuelve si quedó activa.
    """
    with transaction.atomic():
        version = DocumentVersion.objects.filter(id=version_id).first()
        if version is None:
            return False
        siblings = list(
            DocumentVersion.objects.select_for_update()
            .filter(document_id=version.document_id)
            .order_by("version_number")
        )
        active = next((v for v in siblings if v.is_active), None)
        if active is not None and active.version_number > version.version_number:
            DocumentVersion.objects.filter(id=version_id).update(
                status=VersionStatus.READY.value, status_detail=""
            )
            return False
        if active is not None and active.id != version.id:
            DocumentVersion.objects.filter(id=active.id).update(is_active=False)
        DocumentVersion.objects.filter(id=version_id).update(
            status=VersionStatus.READY.value, status_detail="", is_active=True
        )
        return True
