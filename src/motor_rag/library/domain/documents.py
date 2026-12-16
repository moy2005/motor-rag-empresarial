from dataclasses import dataclass, field
from datetime import date, datetime, time, tzinfo
from enum import StrEnum
from pathlib import PurePath
from uuid import UUID

from motor_rag.shared.domain.errors import DomainError, NotFoundError

TITLE_MAX_LENGTH = 200
TAG_MAX_LENGTH = 40
MAX_TAGS = 10


class InvalidTitleError(DomainError):
    code = "invalid_title"
    title = "Escribe un título de hasta 200 caracteres."
    status = 422


class DocumentNotFoundError(NotFoundError):
    """No existe o no tienes permiso: la respuesta es la misma."""


class InvalidTagsError(DomainError):
    code = "invalid_tags"
    title = f"Usa hasta {MAX_TAGS} etiquetas de hasta {TAG_MAX_LENGTH} caracteres cada una."
    status = 422


class InvalidExpiryError(DomainError):
    code = "invalid_expiry"
    title = "La fecha de vencimiento debe ser hoy o posterior."
    status = 422


class RecipientNotFoundError(DomainError):
    code = "recipient_not_found"
    title = "No hay una cuenta activa con ese correo."
    status = 422


class NoRecipientError(DomainError):
    code = "no_recipient"
    title = "Elige una persona o un departamento, solo uno."
    status = 422


class NotArchivedError(DomainError):
    code = "not_archived"
    title = "Primero archiva el documento. Solo los archivados se pueden eliminar."
    status = 409


class Actions:
    DOCUMENT_UPLOADED = "library.document_uploaded"
    VERSION_UPLOADED = "library.version_uploaded"
    VERSION_RETRIED = "library.version_retried"
    DOCUMENT_RENAMED = "library.document_renamed"
    TAGS_CHANGED = "library.tags_changed"
    VISIBILITY_CHANGED = "library.visibility_changed"
    ACCESS_GRANTED = "library.access_granted"
    ACCESS_REVOKED = "library.access_revoked"
    DOCUMENT_ARCHIVED = "library.document_archived"
    DOCUMENT_RESTORED = "library.document_restored"
    DOCUMENT_PURGED = "library.document_purged"
    DOCUMENT_DOWNLOADED = "library.document_downloaded"


class VersionStatus(StrEnum):
    """Una versión se activa solo cuando la ingesta termina (ADR 0015)."""

    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class DocumentSummary:
    id: UUID
    title: str
    department_id: UUID
    visibility: str
    created_at: datetime
    version_id: UUID | None = None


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
    tags: tuple[str, ...] = ()
    status: str = VersionStatus.READY.value


SEARCH_MAX_LENGTH = 100


@dataclass(frozen=True, slots=True)
class DocumentSearch:
    """Filtros del listado. Vacíos, no filtran. `before` pide la página siguiente."""

    text: str = ""
    department_id: UUID | None = None
    tag: str = ""
    kind: str = ""
    visibility: str = ""
    archived: bool = False
    before: UUID | None = None

    @property
    def is_filtered(self) -> bool:
        return bool(self.text or self.department_id or self.tag or self.kind or self.visibility)


@dataclass(frozen=True, slots=True)
class DocumentResults:
    rows: list[DocumentRow]
    next_before: UUID | None


@dataclass(frozen=True, slots=True)
class DocumentDetail:
    id: UUID
    title: str
    department_id: UUID
    visibility: str
    created_by: UUID
    created_at: datetime
    archived_at: datetime | None
    tags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class VersionRow:
    id: UUID
    number: int
    filename: str
    kind: str
    size_bytes: int
    page_count: int | None
    is_active: bool
    uploaded_by: UUID
    created_at: datetime
    status: str = VersionStatus.READY.value
    status_detail: str = ""


@dataclass(frozen=True, slots=True)
class GrantRow:
    id: UUID
    user_id: UUID | None
    department_id: UUID | None
    granted_by: UUID
    expires_at: datetime | None
    created_at: datetime

    def is_current(self, now: datetime) -> bool:
        return self.expires_at is None or self.expires_at > now


@dataclass(frozen=True, slots=True)
class DocumentPage:
    """Lo que la pantalla de un documento muestra a una persona."""

    document: DocumentDetail
    versions: list[VersionRow]
    grants: list[GrantRow] = field(default_factory=list)
    can_read: bool = False
    can_edit: bool = False
    can_manage: bool = False


@dataclass(frozen=True, slots=True)
class Download:
    """Archivo listo para entregar a quien puede leerlo."""

    storage_key: str
    filename: str
    mime_type: str
    size_bytes: int
    version_number: int


def clean_tags(text: str) -> tuple[str, ...]:
    """Separadas por comas; sin repetir (sin importar mayúsculas) y en el orden escrito."""
    seen: dict[str, str] = {}
    for raw in text.split(","):
        name = " ".join(raw.split())
        if not name:
            continue
        if len(name) > TAG_MAX_LENGTH:
            raise InvalidTagsError
        seen.setdefault(name.casefold(), name)
    if len(seen) > MAX_TAGS:
        raise InvalidTagsError
    return tuple(seen.values())


def expiry_end_of_day(day: date | None, today: date, zone: tzinfo) -> datetime | None:
    """Un acceso "hasta el 30 de junio" sirve todo ese día, en la zona de la organización."""
    if day is None:
        return None
    if day < today:
        raise InvalidExpiryError
    return datetime.combine(day, time.max, tzinfo=zone)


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
