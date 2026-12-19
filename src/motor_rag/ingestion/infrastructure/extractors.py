"""Lectores por formato (Strategy). Cada uno entrega páginas; si el archivo no se puede leer,
lanza `IngestionError` con la causa.

Corren dentro del extractor aislado (ADR 0017), que tiene LibreOffice y Tesseract. Sin ellos
(pruebas, plan gratuito) Word se lee solo como texto y las páginas escaneadas quedan sin OCR.
Este módulo no importa Django ni otros módulos: el extractor no los tiene configurados.
"""

import io
import os
import shutil
import subprocess
import tempfile
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO, Protocol
from xml.etree import ElementTree

import pypdfium2

from motor_rag.ingestion.domain.jobs import ErrorCode, IngestionError
from motor_rag.ingestion.domain.pages import (
    ExtractedPage,
    ExtractionMethod,
    TextBox,
    clean_text,
    normalize_box,
)
from motor_rag.ingestion.domain.tables import as_markdown
from motor_rag.ingestion.infrastructure.ocr import TesseractOcr

_WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
# Tope de lectura del XML principal de un DOCX; la subida ya limitó la expansión total.
DOCX_XML_MAX_BYTES = 64 * 1024 * 1024
SOFFICE_TIMEOUT_SECONDS = 180
MAX_SPAN = 63  # Word no permite más columnas


class Reader(Protocol):
    def extract(self, source: BinaryIO) -> Iterator[ExtractedPage]: ...


class PdfExtractor:
    def __init__(
        self,
        ocr: TesseractOcr | None = None,
        *,
        method: str = ExtractionMethod.PDF_TEXT,
        error: ErrorCode = ErrorCode.UNREADABLE_PDF,
    ) -> None:
        self._ocr = ocr
        self._method = method
        self._error = error

    def extract(self, source: BinaryIO) -> Iterator[ExtractedPage]:
        try:
            pdf = pypdfium2.PdfDocument(source.read())
        except pypdfium2.PdfiumError as error:
            raise IngestionError(self._error) from error
        try:
            for index in range(len(pdf)):
                page = self._page(pdf, index)
                if page.needs_ocr and self._ocr is not None:
                    page = self._ocr.read(pdf, index) or page
                yield page
        except pypdfium2.PdfiumError as error:
            raise IngestionError(self._error) from error
        finally:
            pdf.close()

    def _page(self, pdf: pypdfium2.PdfDocument, index: int) -> ExtractedPage:
        page = pdf[index]
        textpage = page.get_textpage()
        try:
            width, height = page.get_size()
            text = clean_text(textpage.get_text_range())
            boxes: list[TextBox] = []
            for rect in range(textpage.count_rects()):
                left, bottom, right, top = textpage.get_rect(rect)
                piece = clean_text(textpage.get_text_bounded(left, bottom, right, top)).strip()
                if piece and width and height:
                    boxes.append(normalize_box(piece, left, bottom, right, top, width, height))
            return ExtractedPage(
                number=index + 1,
                text=text,
                method=self._method,
                width=round(width, 2),
                height=round(height, 2),
                boxes=tuple(boxes),
            )
        finally:
            textpage.close()
            page.close()


class MarkdownExtractor:
    def extract(self, source: BinaryIO) -> Iterator[ExtractedPage]:
        try:
            text = source.read().decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise IngestionError(ErrorCode.UNREADABLE_TEXT) from error
        yield ExtractedPage(number=1, text=clean_text(text), method=ExtractionMethod.MARKDOWN)


def _word_text(node: ElementTree.Element) -> str:
    return "".join(text.text or "" for text in node.iter(f"{_WORD}t"))


def _outermost(node: ElementTree.Element, tag: str) -> Iterator[ElementTree.Element]:
    """Los descendientes con esa etiqueta que no están dentro de otro igual."""
    nested: set[int] = set()
    for child in node.iter(f"{_WORD}{tag}"):
        if id(child) not in nested:
            nested.update(id(inner) for inner in child.iter(f"{_WORD}{tag}"))
            yield child


def _word_rows(table: ElementTree.Element) -> list[list[str]]:
    """Filas del mismo ancho. Una celda combinada ocupa sus columnas: las demás van vacías."""
    rows = []
    for row in _outermost(table, "tr"):
        cells: list[str] = []
        for cell in _outermost(row, "tc"):
            text = " ".join(_word_text(p) for p in cell.iter(f"{_WORD}p"))
            span = cell.find(f"{_WORD}tcPr/{_WORD}gridSpan")
            width = span.get(f"{_WORD}val", "1") if span is not None else "1"
            extra = int(width) - 1 if width.isascii() and width.isdigit() else 0
            cells += [" ".join(text.split()), *[""] * min(max(extra, 0), MAX_SPAN)]
        rows.append(cells)
    columns = max((len(row) for row in rows), default=0)
    return [row + [""] * (columns - len(row)) for row in rows if any(row)]


class DocxTextExtractor:
    """Sin LibreOffice: solo el texto, en una sola página y sin coordenadas. Las tablas se
    escriben por filas, como las de un PDF (ADR 0024)."""

    def extract(self, source: BinaryIO) -> Iterator[ExtractedPage]:
        try:
            with zipfile.ZipFile(io.BytesIO(source.read())) as archive:
                info = archive.getinfo("word/document.xml")
                if info.file_size > DOCX_XML_MAX_BYTES:
                    raise IngestionError(ErrorCode.UNREADABLE_DOCX)
                root = ElementTree.fromstring(archive.read(info))  # noqa: S314 (expat limita entidades)
        except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as error:
            raise IngestionError(ErrorCode.UNREADABLE_DOCX) from error
        lines: list[str] = []
        inside: set[int] = set()  # lo que ya se escribió como parte de una tabla
        for node in root.iter():
            if id(node) in inside:
                continue
            if node.tag == f"{_WORD}p":
                lines.append(_word_text(node))
            elif node.tag == f"{_WORD}tbl":
                rows = _word_rows(node)
                # Con una sola fila o columna es un recuadro para acomodar texto.
                if len(rows) > 1 and len(rows[0]) > 1:
                    lines.append(as_markdown(rows))
                    inside.update(id(child) for child in node.iter())
        text = "\n".join(lines)
        yield ExtractedPage(number=1, text=clean_text(text), method=ExtractionMethod.DOCX_TEXT)


class OfficeExtractor:
    """Word con LibreOffice sin interfaz: se convierte a PDF y se lee como tal, así cada página
    y cada línea tienen su lugar, igual que en lo que imprime Word."""

    def __init__(self, soffice: str, ocr: TesseractOcr | None = None) -> None:
        self._soffice = soffice
        self._pdf = PdfExtractor(
            ocr, method=ExtractionMethod.DOCX_PDF, error=ErrorCode.UNREADABLE_DOCX
        )

    def extract(self, source: BinaryIO) -> Iterator[ExtractedPage]:
        yield from self._pdf.extract(io.BytesIO(self.to_pdf(source.read())))

    def to_pdf(self, data: bytes) -> bytes:
        with tempfile.TemporaryDirectory(prefix="docx-") as folder:
            work = Path(folder)
            (work / "documento.docx").write_bytes(data)
            try:
                subprocess.run(  # noqa: S603 (comando fijo, sin shell)
                    [
                        self._soffice,
                        "--headless",
                        "--norestore",
                        "--nolockcheck",
                        f"-env:UserInstallation={(work / 'perfil').as_uri()}",
                        "--convert-to",
                        "pdf",
                        "--outdir",
                        str(work),
                        str(work / "documento.docx"),
                    ],
                    check=False,
                    capture_output=True,
                    timeout=SOFFICE_TIMEOUT_SECONDS,
                    env={"HOME": folder, "PATH": os.environ.get("PATH", "/usr/bin:/bin")},
                )
            except subprocess.TimeoutExpired as error:
                raise IngestionError(ErrorCode.EXTRACTION_TIMEOUT) from error
            converted = work / "documento.pdf"
            if not converted.is_file() or converted.stat().st_size == 0:
                raise IngestionError(ErrorCode.UNREADABLE_DOCX)
            return converted.read_bytes()


class LocalExtractor:
    """`Extractor` que elige el lector según el tipo real del archivo y aprovecha LibreOffice y
    Tesseract si están instalados."""

    def __init__(self, *, soffice: str | None = None, tesseract: str | None = None) -> None:
        ocr = TesseractOcr(tesseract) if tesseract else None
        self.has_office = soffice is not None
        self.has_ocr = ocr is not None
        docx: OfficeExtractor | DocxTextExtractor = (
            OfficeExtractor(soffice, ocr) if soffice else DocxTextExtractor()
        )
        self._readers: dict[str, Reader] = {
            "pdf": PdfExtractor(ocr),
            "markdown": MarkdownExtractor(),
            "docx": docx,
        }

    @classmethod
    def with_installed_tools(cls) -> "LocalExtractor":
        return cls(soffice=shutil.which("soffice"), tesseract=shutil.which("tesseract"))

    def to_pdf(self, word: bytes) -> bytes | None:
        """Word convertido a PDF; None sin LibreOffice."""
        reader = self._readers["docx"]
        return reader.to_pdf(word) if isinstance(reader, OfficeExtractor) else None

    def extract(self, source: BinaryIO, kind: str) -> Iterator[ExtractedPage]:
        return self._readers[str(kind)].extract(source)
