"""Piezas puras del extractor aislado: transporte de páginas, salida de Tesseract e imagen."""

import pytest

from motor_rag.ingestion.domain.pages import (
    ExtractedPage,
    ExtractionMethod,
    TextBox,
    page_from_dict,
    page_to_dict,
)
from motor_rag.ingestion.infrastructure.ocr import lines_from_tsv, pgm

PAGE = ExtractedPage(
    3,
    "Hola\nmundo",
    ExtractionMethod.DOCX_PDF,
    612.0,
    792.0,
    (TextBox("Hola", 0.1, 0.1, 0.2, 0.12),),
)


class TestTransport:
    def test_round_trip(self) -> None:
        assert page_from_dict(page_to_dict(PAGE)) == PAGE

    def test_pages_without_size(self) -> None:
        page = ExtractedPage(1, "texto", ExtractionMethod.MARKDOWN)
        assert page_from_dict(page_to_dict(page)) == page

    @pytest.mark.parametrize(
        "change",
        [
            {"number": 0},
            {"number": "1"},
            {"width": -5},
            {"height": "alto"},
            {"boxes": [["x", 0.1, 0.1, 1.5, 0.2]]},
            {"boxes": [["x", 0.5, 0.1, 0.2, 0.2]]},
        ],
    )
    def test_rejects_invalid_values(self, change: dict[str, object]) -> None:
        with pytest.raises((ValueError, TypeError)):
            page_from_dict({**page_to_dict(PAGE), **change})

    def test_word_converted_to_pdf_can_need_ocr(self) -> None:
        assert ExtractedPage(1, "", ExtractionMethod.DOCX_PDF).needs_ocr
        assert not ExtractedPage(1, "", ExtractionMethod.OCR).needs_ocr
        assert not ExtractedPage(1, "", ExtractionMethod.DOCX_TEXT).needs_ocr


HEADER = (
    "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
)


def word(block: int, par: int, line: int, left: int, top: int, text: str, conf: float = 95) -> str:
    return f"5\t1\t{block}\t{par}\t{line}\t1\t{left}\t{top}\t100\t20\t{conf}\t{text}"


class TestTesseractOutput:
    def test_groups_words_by_line_and_paragraph(self) -> None:
        tsv = "\n".join(
            [
                HEADER,
                "4\t1\t1\t1\t1\t0\t0\t0\t0\t0\t-1\t",
                word(1, 1, 1, 100, 100, "Los"),
                word(1, 1, 1, 210, 102, "viáticos"),
                word(1, 1, 2, 100, 130, "se"),
                word(2, 1, 1, 100, 400, "Sanciones"),
            ]
        )
        text, boxes = lines_from_tsv(tsv, 1000, 2000)
        assert text == "Los viáticos\nse\n\nSanciones"
        assert [b.text for b in boxes] == ["Los viáticos", "se", "Sanciones"]
        first = boxes[0]
        assert (first.x0, first.y0, first.x1, first.y1) == (0.1, 0.05, 0.31, 0.061)

    def test_skips_noise_and_bad_rows(self) -> None:
        tsv = "\n".join(
            [
                HEADER,
                word(1, 1, 1, 10, 10, "ruido", conf=5),
                word(1, 1, 1, 10, 10, "   "),
                "5\t1\t1\t1\t1\t1\tx\t10\t10\t10\t90\tmal",
                "corta",
            ]
        )
        assert lines_from_tsv(tsv, 100, 100) == ("", ())

    def test_boxes_never_leave_the_page(self) -> None:
        _, [box] = lines_from_tsv("\n".join([HEADER, word(1, 1, 1, 950, 990, "borde")]), 1000, 1000)
        assert (box.x1, box.y1) == (1.0, 1.0)


def test_pgm_drops_row_padding() -> None:
    # 2x2 píxeles con 2 bytes de relleno por fila.
    image = pgm(bytes([1, 2, 0, 0, 3, 4, 0, 0]), 2, 2, 4)
    assert image == b"P5 2 2 255\n" + bytes([1, 2, 3, 4])
