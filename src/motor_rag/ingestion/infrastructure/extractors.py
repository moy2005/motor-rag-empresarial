"""Lectores por formato (Strategy). Cada uno entrega páginas; si el archivo no se puede leer,
lanza `IngestionError` con la causa. En el PR 4 de la fase 5 corren en un contenedor aislado."""

import io
import zipfile
from collections.abc import Iterator
from typing import BinaryIO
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
from motor_rag.library.api import FileKind

_WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
# Tope de lectura del XML principal de un DOCX; la subida ya limitó la expansión total.
DOCX_XML_MAX_BYTES = 64 * 1024 * 1024


class PdfExtractor:
    def extract(self, source: BinaryIO) -> Iterator[ExtractedPage]:
        try:
            pdf = pypdfium2.PdfDocument(source.read())
        except pypdfium2.PdfiumError as error:
            raise IngestionError(ErrorCode.UNREADABLE_PDF) from error
        try:
            for index in range(len(pdf)):
                yield self._page(pdf, index)
        except pypdfium2.PdfiumError as error:
            raise IngestionError(ErrorCode.UNREADABLE_PDF) from error
        finally:
            pdf.close()

    @staticmethod
    def _page(pdf: pypdfium2.PdfDocument, index: int) -> ExtractedPage:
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
                method=ExtractionMethod.PDF_TEXT,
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


class DocxTextExtractor:
    """Provisional: solo el texto, en una página. El PR 4 lo cambia por LibreOffice, que da
    páginas y coordenadas como un PDF."""

    def extract(self, source: BinaryIO) -> Iterator[ExtractedPage]:
        try:
            with zipfile.ZipFile(io.BytesIO(source.read())) as archive:
                info = archive.getinfo("word/document.xml")
                if info.file_size > DOCX_XML_MAX_BYTES:
                    raise IngestionError(ErrorCode.UNREADABLE_DOCX)
                root = ElementTree.fromstring(archive.read(info))  # noqa: S314 (expat limita entidades)
        except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as error:
            raise IngestionError(ErrorCode.UNREADABLE_DOCX) from error
        paragraphs = [
            "".join(node.text or "" for node in paragraph.iter(f"{_WORD}t"))
            for paragraph in root.iter(f"{_WORD}p")
        ]
        text = "\n".join(paragraph for paragraph in paragraphs)
        yield ExtractedPage(number=1, text=clean_text(text), method=ExtractionMethod.DOCX_TEXT)


class ExtractorByKind:
    """`Extractor` que elige el lector según el tipo real del archivo."""

    def __init__(self) -> None:
        self._readers: dict[FileKind, PdfExtractor | MarkdownExtractor | DocxTextExtractor] = {
            FileKind.PDF: PdfExtractor(),
            FileKind.MARKDOWN: MarkdownExtractor(),
            FileKind.DOCX: DocxTextExtractor(),
        }

    def extract(self, source: BinaryIO, kind: FileKind) -> Iterator[ExtractedPage]:
        return self._readers[kind].extract(source)
