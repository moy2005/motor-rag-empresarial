"""Validación por contenido real. Los archivos se fabrican en la prueba: nada real en el repo."""

import io
import zipfile
from pathlib import Path

import pypdfium2
import pytest

from motor_rag.library.application.ports import IncomingFile
from motor_rag.library.domain.files import (
    MEGABYTE,
    CorruptFileError,
    EncryptedFileError,
    ExtensionMismatchError,
    FileKind,
    NotUtf8Error,
    SuspiciousArchiveError,
    TooManyPagesError,
    UnsupportedFileError,
    UploadLimits,
)
from motor_rag.library.infrastructure import inspection
from motor_rag.library.infrastructure.inspection import OLE_MAGIC, ContentInspector

LIMITS = UploadLimits(max_bytes=5 * MEGABYTE)


def pdf_bytes(pages: int = 1) -> bytes:
    document = pypdfium2.PdfDocument.new()
    for _ in range(pages):
        document.new_page(200, 200)
    buffer = io.BytesIO()
    document.save(buffer)
    document.close()
    return buffer.getvalue()


def docx_bytes(extra: dict[str, bytes] | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", "<w:document/>")
        for name, data in (extra or {}).items():
            archive.writestr(name, data)
    return buffer.getvalue()


def check(tmp_path: Path, name: str, data: bytes, limits: UploadLimits = LIMITS) -> object:
    path = tmp_path / "subida"
    path.write_bytes(data)
    return ContentInspector().inspect(IncomingFile(name, path, len(data)), limits)


def test_valid_pdf(tmp_path: Path) -> None:
    facts = check(tmp_path, "informe.pdf", pdf_bytes(3))
    assert facts.kind is FileKind.PDF  # type: ignore[attr-defined]
    assert facts.page_count == 3  # type: ignore[attr-defined]
    assert len(facts.sha256) == 64  # type: ignore[attr-defined]


def test_valid_docx_and_markdown(tmp_path: Path) -> None:
    assert check(tmp_path, "c.docx", docx_bytes()).kind is FileKind.DOCX  # type: ignore[attr-defined]
    facts = check(tmp_path, "n.md", "# Título\n\nAcentos: áéíóú ñ".encode())
    assert facts.kind is FileKind.MARKDOWN  # type: ignore[attr-defined]
    assert facts.page_count is None  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("informe.docx", pdf_bytes()),
        ("informe.md", pdf_bytes()),
        ("contrato.pdf", docx_bytes()),
        ("notas.pdf", b"# Solo texto\n"),
        ("notas.docx", b"# Solo texto\n"),
    ],
)
def test_fake_extensions_are_rejected(tmp_path: Path, name: str, data: bytes) -> None:
    with pytest.raises(ExtensionMismatchError):
        check(tmp_path, name, data)


def test_zip_that_is_not_word(tmp_path: Path) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("hola.txt", "hola")
    with pytest.raises(ExtensionMismatchError):
        check(tmp_path, "falso.docx", buffer.getvalue())


def test_binary_content_is_unsupported(tmp_path: Path) -> None:
    with pytest.raises(UnsupportedFileError):
        check(tmp_path, "notas.md", b"\x89PNG\r\n\x1a\n\x00\x00binario")


def test_password_protected_word_is_encrypted(tmp_path: Path) -> None:
    with pytest.raises(EncryptedFileError):
        check(tmp_path, "secreto.docx", OLE_MAGIC + b"\x00" * 600)


def test_password_protected_pdf_is_encrypted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def locked(*_args: object) -> None:
        raise pypdfium2.PdfiumError("password", err_code=inspection.PDFIUM_PASSWORD_ERROR)

    data = pdf_bytes()
    monkeypatch.setattr(f"{inspection.__name__}.pypdfium2.PdfDocument", locked)
    with pytest.raises(EncryptedFileError):
        check(tmp_path, "secreto.pdf", data)


def test_broken_pdf_is_corrupt(tmp_path: Path) -> None:
    with pytest.raises(CorruptFileError):
        check(tmp_path, "roto.pdf", b"%PDF-1.7\nesto no es un pdf")


def test_too_many_pages(tmp_path: Path) -> None:
    with pytest.raises(TooManyPagesError, match="2 páginas"):
        check(
            tmp_path, "largo.pdf", pdf_bytes(3), UploadLimits(max_bytes=MEGABYTE, max_pdf_pages=2)
        )


def test_zip_bomb_is_rejected(tmp_path: Path) -> None:
    bomb = docx_bytes({"word/media/relleno.bin": b"\x00" * (20 * MEGABYTE)})
    with pytest.raises(SuspiciousArchiveError):
        check(tmp_path, "bomba.docx", bomb)


def test_markdown_must_be_utf8(tmp_path: Path) -> None:
    with pytest.raises(NotUtf8Error):
        check(tmp_path, "notas.md", "Año y acción".encode("latin-1"))
