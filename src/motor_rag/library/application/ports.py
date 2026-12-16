from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Protocol
from uuid import UUID

from motor_rag.access.api import ListFilter, Visibility
from motor_rag.library.domain.documents import DocumentRow, DocumentSummary
from motor_rag.library.domain.files import FileFacts, UploadLimits

# Clave de almacenamiento para un contenido, a partir de su hash.
type KeyBuilder = Callable[[str], str]


@dataclass(frozen=True, slots=True)
class IncomingFile:
    """Archivo recibido, ya en disco temporal."""

    filename: str
    path: Path
    size_bytes: int


class FileStorage(Protocol):
    """Dónde viven los archivos: disco local en desarrollo; Cloudinary en línea (ADR 0014)."""

    def save(self, key: str, source: BinaryIO) -> None: ...
    def open(self, key: str) -> BinaryIO: ...
    def exists(self, key: str) -> bool: ...
    def delete(self, key: str) -> None: ...


class FileInspector(Protocol):
    def inspect(self, incoming: IncomingFile, limits: UploadLimits) -> FileFacts:
        """Valida el tipo real, el cifrado y los límites. Lanza un `InvalidFileError`."""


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

    def recent(self, visible: ListFilter, limit: int) -> list[DocumentRow]:
        """Documentos vigentes que cumplen el filtro, del más nuevo al más viejo."""
