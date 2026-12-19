"""Word y OCR con las herramientas reales, dentro de la imagen del extractor:
docker compose --profile test run --rm extractor-tests

Fuera de esa imagen se omiten: LibreOffice y Tesseract no están instalados."""

import io
import shutil

import pytest

from motor_rag.ingestion.domain.jobs import ErrorCode, IngestionError
from motor_rag.ingestion.domain.pages import ExtractionMethod
from motor_rag.ingestion.infrastructure.extractors import LocalExtractor
from motor_rag.ingestion.infrastructure.render_page import render_page
from tests.fixtures.office import docx_with
from tests.fixtures.pdfs import scanned_pdf, text_pdf

pytestmark = pytest.mark.skipif(
    not (shutil.which("soffice") and shutil.which("tesseract")),
    reason="requiere la imagen del extractor (LibreOffice y Tesseract)",
)


@pytest.fixture(scope="module")
def tools() -> LocalExtractor:
    extractor = LocalExtractor.with_installed_tools()
    assert extractor.has_office
    assert extractor.has_ocr
    return extractor


class TestWord:
    def test_has_real_pages_with_positions(self, tools: LocalExtractor) -> None:
        paragraphs = [f"Cláusula {i}. El proveedor entrega a tiempo." for i in range(1, 121)]
        pages = list(tools.extract(io.BytesIO(docx_with(paragraphs)), "docx"))
        assert len(pages) > 1
        assert all(p.method == ExtractionMethod.DOCX_PDF for p in pages)
        assert "Cláusula 1." in pages[0].text
        assert "Cláusula 120." in pages[-1].text
        assert pages[0].boxes
        assert pages[0].width
        assert pages[0].height

    def test_its_pdf_has_the_page_the_coordinates_come_from(self, tools: LocalExtractor) -> None:
        data = docx_with(["El proveedor entrega a tiempo."])
        pdf = tools.to_pdf(data)
        assert pdf is not None
        [read] = LocalExtractor().extract(io.BytesIO(pdf), "pdf")
        [original] = tools.extract(io.BytesIO(data), "docx")
        assert read.boxes == original.boxes
        assert render_page(pdf, 1).startswith(b"\x89PNG")

    def test_damaged_word_says_so(self, tools: LocalExtractor) -> None:
        with pytest.raises(IngestionError) as error:
            list(tools.extract(io.BytesIO(b"PK\x03\x04 no es un Word"), "docx"))
        assert error.value.error_code is ErrorCode.UNREADABLE_DOCX


class TestOcr:
    def test_reads_a_scanned_page(self, tools: LocalExtractor) -> None:
        lines = ["REGLAMENTO DE VIAJES", "Los viaticos se comprueban en diez dias habiles."]
        [page] = list(tools.extract(io.BytesIO(scanned_pdf(lines)), "pdf"))
        assert page.method == ExtractionMethod.OCR
        assert not page.needs_ocr
        text = page.text.casefold()
        assert "reglamento" in text
        assert "viaticos" in text
        assert "comprueban" in text
        assert page.boxes
        assert all(0 <= b.x0 <= b.x1 <= 1 and 0 <= b.y0 <= b.y1 <= 1 for b in page.boxes)
        # El título queda arriba: la caja sigue a la imagen.
        assert page.boxes[0].y0 < 0.2

    def test_pages_with_text_skip_ocr(self, tools: LocalExtractor) -> None:
        data = text_pdf([["Texto suficiente para no pedir OCR."]])
        [page] = list(tools.extract(io.BytesIO(data), "pdf"))
        assert page.method == ExtractionMethod.PDF_TEXT

    def test_blank_page_stays_marked(self, tools: LocalExtractor) -> None:
        [page] = list(tools.extract(io.BytesIO(text_pdf([[]])), "pdf"))
        assert page.needs_ocr
