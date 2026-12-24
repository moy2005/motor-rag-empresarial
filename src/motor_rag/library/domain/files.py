"""Tipos de archivo aceptados y por qué se rechaza uno. Los mensajes dicen qué hacer."""

from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from pathlib import PurePath

from motor_rag.shared.domain.errors import DomainError

MEGABYTE = 1024 * 1024


class FileKind(StrEnum):
    PDF = "pdf"
    DOCX = "docx"
    MARKDOWN = "markdown"

    @property
    def extensions(self) -> frozenset[str]:
        return {
            FileKind.PDF: frozenset({".pdf"}),
            FileKind.DOCX: frozenset({".docx"}),
            FileKind.MARKDOWN: frozenset({".md", ".markdown"}),
        }[self]

    @property
    def mime_type(self) -> str:
        return {
            FileKind.PDF: "application/pdf",
            FileKind.DOCX: (
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            ),
            FileKind.MARKDOWN: "text/markdown; charset=utf-8",
        }[self]

    @property
    def label(self) -> str:
        return {FileKind.PDF: "PDF", FileKind.DOCX: "Word", FileKind.MARKDOWN: "Markdown"}[self]

    @classmethod
    def from_value(cls, value: str) -> "FileKind | None":
        return next((kind for kind in cls if kind.value == value), None)

    @classmethod
    def from_mime_type(cls, mime_type: str) -> "FileKind | None":
        return next((kind for kind in cls if kind.mime_type == mime_type), None)

    @classmethod
    def from_extension(cls, filename: str) -> "FileKind | None":
        suffix = PurePath(filename).suffix.lower()
        return next((kind for kind in cls if suffix in kind.extensions), None)


@dataclass(frozen=True, slots=True)
class UploadLimits:
    max_bytes: int
    # Por persona en 24 horas; sin valor, sin límite.
    daily_bytes: int | None = None
    daily_files: int | None = None
    max_pdf_pages: int = 2000
    max_docx_expanded_bytes: int = 200 * MEGABYTE
    max_docx_ratio: int = 100
    max_docx_entries: int = 5000


@dataclass(frozen=True, slots=True)
class FileFacts:
    """Lo que se sabe de un archivo ya validado."""

    kind: FileKind
    sha256: str
    size_bytes: int
    page_count: int | None


class InvalidFileError(DomainError):
    code = "invalid_file"
    title = "No se pudo aceptar el archivo."
    status = 422


class InspectionUnavailableError(DomainError):
    """El extractor aislado no respondió: el archivo no se revisó y no se guarda."""

    code = "inspection_unavailable"
    title = "No se pudo revisar el archivo en este momento. Intenta de nuevo en unos minutos."
    status = 503


class UnsupportedFileError(InvalidFileError):
    code = "unsupported_file"
    title = "Solo se aceptan archivos PDF, Word (.docx) y Markdown (.md)."


class ExtensionMismatchError(InvalidFileError):
    code = "extension_mismatch"
    title = (
        "La extensión del archivo no coincide con su contenido. "
        "Revisa que no le hayan cambiado la extensión y vuelve a subirlo."
    )


class EmptyFileError(InvalidFileError):
    code = "empty_file"
    title = "El archivo está vacío."


class FileTooLargeError(InvalidFileError):
    code = "file_too_large"
    title = "El archivo es demasiado grande."

    def __init__(self, max_bytes: int) -> None:
        megabytes = max_bytes // MEGABYTE
        super().__init__(
            f"El archivo pesa más de {megabytes} MB. Divídelo o reduce su tamaño "
            "y vuelve a subirlo."
        )


class EncryptedFileError(InvalidFileError):
    code = "encrypted_file"
    title = "Este archivo está protegido con contraseña. Quítala y vuelve a subirlo."


class TooManyPagesError(InvalidFileError):
    code = "too_many_pages"
    title = "El PDF tiene demasiadas páginas."

    def __init__(self, max_pages: int) -> None:
        super().__init__(f"El PDF tiene más de {max_pages} páginas. Divídelo en partes.")


class CorruptFileError(InvalidFileError):
    code = "corrupt_file"
    title = (
        "No se pudo abrir el archivo; parece dañado. "
        "Ábrelo en tu equipo, guárdalo de nuevo y vuelve a subirlo."
    )


class SuspiciousArchiveError(InvalidFileError):
    code = "suspicious_archive"
    title = (
        "El documento de Word se expande a un tamaño excesivo y no se puede procesar. "
        "Guárdalo de nuevo desde Word o conviértelo a PDF."
    )


class NotUtf8Error(InvalidFileError):
    code = "not_utf8"
    title = "El archivo Markdown debe estar guardado en UTF-8. Guárdalo con esa codificación."


def expected_kind(filename: str) -> FileKind:
    kind = FileKind.from_extension(filename)
    if kind is None:
        raise UnsupportedFileError
    return kind


def check_size(size_bytes: int, limits: UploadLimits) -> None:
    if size_bytes <= 0:
        raise EmptyFileError
    if size_bytes > limits.max_bytes:
        raise FileTooLargeError(limits.max_bytes)


def check_docx_expansion(
    entries: int, compressed_bytes: int, expanded_bytes: int, limits: UploadLimits
) -> None:
    """Defensa contra bombas ZIP: demasiados archivos o una expansión desproporcionada."""
    if entries > limits.max_docx_entries or expanded_bytes > limits.max_docx_expanded_bytes:
        raise SuspiciousArchiveError
    if compressed_bytes and expanded_bytes / compressed_bytes > limits.max_docx_ratio:
        raise SuspiciousArchiveError


QUOTA_WINDOW = timedelta(hours=24)


@dataclass(frozen=True, slots=True)
class UploadUse:
    """Lo que una persona subió en las últimas 24 horas."""

    files: int = 0
    size_bytes: int = 0


class InfectedFileError(DomainError):
    code = "infected_file"
    title = "El antivirus encontró una amenaza en este archivo y no se guardó."
    status = 422


class ScannerUnavailableError(DomainError):
    """El antivirus está configurado pero no pudo revisar: no se guarda sin revisión."""

    code = "scanner_unavailable"
    title = (
        "El antivirus no pudo revisar el archivo, así que no se guardó. Inténtalo en unos "
        "minutos; si se repite, avisa a quien administra Docta."
    )
    status = 503


class FileStoreDownError(DomainError, ConnectionError):
    """También es `ConnectionError`: la ingesta la reintenta como a cualquier falla de red."""

    code = "file_store_down"
    title = "El almacén de archivos no responde. Inténtalo en unos minutos."
    status = 503


class UploadQuotaError(DomainError):
    code = "upload_quota"
    title = "Llegaste al límite de subida."
    status = 429


def check_quota(limits: UploadLimits, used: UploadUse, size_bytes: int) -> None:
    """Lanza `UploadQuotaError` si este archivo pasaría el límite de 24 horas."""
    if limits.daily_files is not None and used.files + 1 > limits.daily_files:
        plural = "archivo" if limits.daily_files == 1 else "archivos"
        raise UploadQuotaError(
            f"Puedes subir {limits.daily_files} {plural} cada 24 horas. "
            "Vuelve a intentarlo más tarde."
        )
    if limits.daily_bytes is not None and used.size_bytes + size_bytes > limits.daily_bytes:
        left = max(limits.daily_bytes - used.size_bytes, 0) // MEGABYTE
        raise UploadQuotaError(
            f"Puedes subir {limits.daily_bytes // MEGABYTE} MB cada 24 horas y te quedan "
            f"{left} MB. Vuelve a intentarlo más tarde."
        )
