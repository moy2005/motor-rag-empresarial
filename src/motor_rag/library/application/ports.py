from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import BinaryIO, Protocol
from uuid import UUID

from motor_rag.access.api import DocumentFacts, ListFilter, Visibility
from motor_rag.library.domain.documents import (
    DocumentDetail,
    DocumentRow,
    DocumentSearch,
    DocumentSummary,
    Download,
    GrantRow,
    VersionRow,
)
from motor_rag.library.domain.files import FileFacts, UploadLimits, UploadUse

# Clave de almacenamiento para un contenido, a partir de su hash.
type KeyBuilder = Callable[[str], str]


@dataclass(frozen=True, slots=True)
class IncomingFile:
    """Archivo recibido, ya en disco temporal."""

    filename: str
    path: Path
    size_bytes: int


class IngestionQueue(Protocol):
    """Pide procesar una versión. La biblioteca no conoce la ingesta (ADR 0015)."""

    def request(self, version_id: UUID, requested_by: UUID) -> None: ...


class FileStorage(Protocol):
    """Dónde viven los archivos: disco local en desarrollo; Cloudinary en línea (ADR 0014)."""

    def save(self, key: str, source: BinaryIO) -> None: ...
    def open(self, key: str) -> BinaryIO: ...
    def exists(self, key: str) -> bool: ...
    def delete(self, key: str) -> None: ...


class FileInspector(Protocol):
    def inspect(self, incoming: IncomingFile, limits: UploadLimits) -> FileFacts:
        """Valida el tipo real, el cifrado y los límites. Lanza un `InvalidFileError`."""


class VirusScanner(Protocol):
    def scan(self, path: Path) -> None:
        """Lanza `InfectedFileError` o, si no pudo revisar, `ScannerUnavailableError`."""


@dataclass(frozen=True, slots=True)
class NewDocument:
    title: str
    department_id: UUID
    visibility: Visibility
    created_by: UUID
    original_filename: str


class Library(Protocol):
    def blob_key(self, sha256: str) -> str | None:
        """Clave del archivo si ya existe uno con ese contenido."""

    def add_blob(self, facts: FileFacts, storage_key: str) -> None: ...

    def create_document(self, new: NewDocument, facts: FileFacts) -> DocumentSummary:
        """Crea el documento con su primera versión, activa."""

    def grant_user(self, document_id: UUID, user_id: UUID, granted_by: UUID) -> None: ...

    def search(
        self,
        visible: ListFilter,
        criteria: DocumentSearch,
        limit: int,
        *,
        archived_in: frozenset[UUID] = frozenset(),
    ) -> list[DocumentRow]:
        """Documentos que cumplen la política y los filtros, del más nuevo al más viejo.

        Sin `archived_in`, solo los vigentes; con él, solo los archivados de esos departamentos.
        """

    def tags_in_use(self, visible: ListFilter) -> list[str]:
        """Etiquetas de los documentos que la persona ve, para el filtro."""

    def detail(
        self, document_id: UUID, now: datetime
    ) -> tuple[DocumentDetail, DocumentFacts] | None:
        """El documento y los datos que deciden quién lo lee (solo accesos vigentes en `now`)."""

    def versions(self, document_id: UUID) -> list[VersionRow]: ...

    def readable_in_database(self, document_id: UUID) -> bool:
        """La segunda barrera responde por su cuenta si la persona fijada lee el documento."""

    def download(self, document_id: UUID, version_number: int | None) -> Download | None:
        """El archivo de esa versión, o de la activa si no se indica."""

    def grants(self, document_id: UUID) -> list[GrantRow]: ...

    def add_version(
        self, document_id: UUID, facts: FileFacts, filename: str, uploaded_by: UUID
    ) -> tuple[int, UUID]:
        """Agrega la versión siguiente, en proceso. La activa sigue siéndolo hasta publicarla.

        Devuelve el número y el id de la versión nueva.
        """

    def retry_version(self, document_id: UUID, version_number: int) -> UUID | None:
        """Vuelve a «procesando» una versión que falló. None si no existe o no había fallado."""
        ...

    def rename(self, document_id: UUID, title: str) -> None: ...

    def set_tags(self, document_id: UUID, names: tuple[str, ...]) -> None: ...

    def set_visibility(self, document_id: UUID, visibility: Visibility) -> None: ...

    def grant(
        self,
        document_id: UUID,
        *,
        user_id: UUID | None,
        department_id: UUID | None,
        expires_at: datetime | None,
        granted_by: UUID,
    ) -> UUID:
        """Crea el acceso o, si ya existía para ese destinatario, cambia su vencimiento."""

    def revoke(self, document_id: UUID, grant_id: UUID) -> GrantRow | None: ...

    def set_archived(self, document_id: UUID, archived_at: datetime | None) -> None: ...

    def purge(self, document_id: UUID) -> list[str]:
        """Borra el documento y lo que depende de él. Devuelve las claves de los archivos
        que ya nadie usa, y las anota para borrarlos del almacén cuando la transacción termine."""

    def claim(self, key: str) -> bool:
        """Quita un borrado pendiente (`PendingDeletions`)."""

    def uploads_since(self, user_id: UUID, since: datetime) -> UploadUse:
        """Lo que esa persona subió desde `since`, aunque ya no pueda ver los documentos."""
        ...
