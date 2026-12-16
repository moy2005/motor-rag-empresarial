from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePath
from uuid import UUID

from motor_rag.shared.domain.errors import DomainError, NotFoundError

TITLE_MAX_LENGTH = 200


class InvalidTitleError(DomainError):
    code = "invalid_title"
    title = "Escribe un título de hasta 200 caracteres."
    status = 422


class DocumentNotFoundError(NotFoundError):
    """No existe o no tienes permiso: la respuesta es la misma."""


class Actions:
    DOCUMENT_UPLOADED = "library.document_uploaded"


@dataclass(frozen=True, slots=True)
class DocumentSummary:
    id: UUID
    title: str
    department_id: UUID
    visibility: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class DocumentRow:
    id: UUID
    title: str
    department_id: UUID
    visibility: str
    kind: str
    size_bytes: int
    page_count: int | None
    created_at: datetime


def clean_title(title: str, filename: str) -> str:
    """Sin título, se usa el nombre del archivo sin extensión."""
    cleaned = " ".join(title.split()) or " ".join(PurePath(filename).stem.split())
    if not cleaned or len(cleaned) > TITLE_MAX_LENGTH:
        raise InvalidTitleError
    return cleaned


def safe_filename(filename: str) -> str:
    """Solo el nombre, sin rutas ni caracteres de control, para mostrarlo y descargarlo."""
    name = PurePath(filename.replace("\\", "/")).name
    name = "".join(ch for ch in name if ch.isprintable() and ch not in '"<>|:*?')
    return name[:255] or "documento"
