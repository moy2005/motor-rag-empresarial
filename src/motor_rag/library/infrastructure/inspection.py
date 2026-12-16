"""Validación del contenido real de un archivo. No confía en la extensión ni en el navegador."""

import hashlib
import zipfile
from pathlib import Path

import pypdfium2

from motor_rag.library.application.ports import IncomingFile
from motor_rag.library.domain.files import (
    CorruptFileError,
    EncryptedFileError,
    ExtensionMismatchError,
    FileFacts,
    FileKind,
    NotUtf8Error,
    TooManyPagesError,
    UnsupportedFileError,
    UploadLimits,
    check_docx_expansion,
    check_size,
    expected_kind,
)

PDF_MAGIC = b"%PDF-"
ZIP_MAGIC = b"PK\x03\x04"
# Contenedor OLE: así se guardan los Office cifrados con contraseña y los .doc antiguos.
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
DOCX_REQUIRED = frozenset({"[Content_Types].xml", "word/document.xml"})
PDFIUM_PASSWORD_ERROR = 4


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _sniff(head: bytes) -> FileKind | None:
    if PDF_MAGIC in head[:1024]:
        return FileKind.PDF
    if head.startswith(ZIP_MAGIC):
        return FileKind.DOCX
    if head.startswith(OLE_MAGIC):
        return None
    if b"\x00" not in head:
        return FileKind.MARKDOWN
    return None


def _pdf_pages(path: Path, limits: UploadLimits) -> int:
    try:
        document = pypdfium2.PdfDocument(path)
    except pypdfium2.PdfiumError as error:
        if getattr(error, "err_code", None) == PDFIUM_PASSWORD_ERROR:
            raise EncryptedFileError from error
        raise CorruptFileError from error
    try:
        pages = len(document)
    finally:
        document.close()
    if pages == 0:
        raise CorruptFileError
    if pages > limits.max_pdf_pages:
        raise TooManyPagesError(limits.max_pdf_pages)
    return pages


def _check_docx(path: Path, size_bytes: int, limits: UploadLimits) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            names = {entry.filename for entry in entries}
            if not names >= DOCX_REQUIRED:
                raise ExtensionMismatchError
            if any(entry.flag_bits & 0x1 for entry in entries):
                raise EncryptedFileError
            check_docx_expansion(
                len(entries), size_bytes, sum(entry.file_size for entry in entries), limits
            )
            if archive.testzip() is not None:
                raise CorruptFileError
    except zipfile.BadZipFile as error:
        raise CorruptFileError from error


def _check_markdown(path: Path) -> None:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise NotUtf8Error from error
    if "\x00" in text:
        raise ExtensionMismatchError


class ContentInspector:
    def inspect(self, incoming: IncomingFile, limits: UploadLimits) -> FileFacts:
        expected = expected_kind(incoming.filename)
        size = incoming.path.stat().st_size
        check_size(size, limits)
        with incoming.path.open("rb") as source:
            head = source.read(4096)
        if head.startswith(OLE_MAGIC) and expected is FileKind.DOCX:
            raise EncryptedFileError
        actual = _sniff(head)
        if actual is None:
            raise UnsupportedFileError
        if actual is not expected:
            raise ExtensionMismatchError
        pages = None
        if actual is FileKind.PDF:
            pages = _pdf_pages(incoming.path, limits)
        elif actual is FileKind.DOCX:
            _check_docx(incoming.path, size, limits)
        else:
            _check_markdown(incoming.path)
        return FileFacts(
            kind=actual, sha256=_sha256(incoming.path), size_bytes=size, page_count=pages
        )
