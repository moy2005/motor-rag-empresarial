"""Tablas de un PDF: qué se reconoce, qué se deja como estaba y qué ve el resto del sistema."""

import io
from itertools import pairwise

import pytest

from motor_rag.evaluation.domain.corpus import Format, SourceDocument
from motor_rag.evaluation.infrastructure.files import read_corpus
from motor_rag.evaluation.infrastructure.render import render
from motor_rag.ingestion.domain.chunking import Kind, blocks_from
from motor_rag.ingestion.domain.cleaning import clean
from motor_rag.ingestion.domain.highlight import locate, mark
from motor_rag.ingestion.domain.pages import ExtractedPage, ExtractionMethod, TextBox
from motor_rag.ingestion.domain.tables import with_tables
from motor_rag.ingestion.infrastructure.extractors import DocxTextExtractor, PdfExtractor
from tests.fixtures.office import docx_from, paragraph, table

WIDTH, HEIGHT, LETTER = 612.0, 792.0, 10.0
Text = tuple[str, float, float]  # texto, x y renglón (en puntos, desde arriba)


def page(*texts: Text, method: str = ExtractionMethod.PDF_TEXT, number: int = 1) -> ExtractedPage:
    """Una página con letras de 10 puntos y 5 de ancho, en el orden en que se dibujó."""
    boxes = [
        TextBox(
            text,
            x / WIDTH,
            y / HEIGHT,
            min(1.0, (x + 5 * len(text)) / WIDTH),
            (y + LETTER) / HEIGHT,
        )
        for text, x, y in texts
    ]
    joined = texts[0][0]
    for before, (text, _, y) in pairwise(texts):
        joined += (" " if y == before[2] else "\n") + text
    return ExtractedPage(number, joined, method, WIDTH, HEIGHT, tuple(boxes))


def grid(*rows: list[str], top: float = 100, pitch: float = 20, width: float = 150) -> list[Text]:
    """Celdas en columnas parejas; una celda vacía no dibuja nada."""
    return [
        (cell, 72 + column * width, top + row * pitch)
        for row, cells in enumerate(rows)
        for column, cell in enumerate(cells)
        if cell
    ]


def rows_of(text: str) -> list[list[str]]:
    return [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in text.split("\n")
        if line.startswith("|") and "---" not in line
    ]


EXPENSES = (
    ["Concepto", "Nacional", "Internacional"],
    ["Alimentos", "750 pesos", "70 dólares"],
    ["Traslados", "400 pesos", "40 dólares"],
)


class TestTables:
    def test_rows_and_columns_are_kept(self) -> None:
        source = page(
            ("2. Topes diarios", 72, 80), *grid(*EXPENSES), ("Los topes son por persona.", 72, 170)
        )
        assert with_tables(source).text == (
            "2. Topes diarios\n"
            "| Concepto | Nacional | Internacional |\n"
            "| --- | --- | --- |\n"
            "| Alimentos | 750 pesos | 70 dólares |\n"
            "| Traslados | 400 pesos | 40 dólares |\n"
            "Los topes son por persona."
        )

    def test_empty_cells_stay_in_their_column(self) -> None:
        rows = (["Área", "2025", "2026"], ["Legal", "", "9"], ["Compras", "3", ""])
        assert rows_of(with_tables(page(*grid(*rows))).text) == list(rows)

    def test_a_cell_in_two_lines_is_one_cell(self) -> None:
        source = page(
            *grid(["Puesto", "Tarea", "Plazo"]),
            ("Coordinación", 72, 120),
            ("de almacén", 72, 132),
            ("Firma el con-", 222, 120),
            ("teo semanal", 222, 132),
            ("3 días", 372, 120),
            *grid(["Gerencia", "Autoriza", "5 días"], top=152),
        )
        assert rows_of(with_tables(source).text)[1:] == [
            ["Coordinación de almacén", "Firma el conteo semanal", "3 días"],
            ["Gerencia", "Autoriza", "5 días"],
        ]

    def test_a_cell_in_two_lines_drawn_line_by_line(self) -> None:
        source = page(
            *grid(["Puesto", "Tarea", "Plazo"], ["Analista", "Captura", "1 día"]),
            *grid(["Gerencia", "Autoriza las", "5 días"], top=140),
            ("compras", 222, 152),
        )
        result = with_tables(source)
        assert rows_of(result.text)[-1] == ["Gerencia", "Autoriza las compras", "5 días"]
        # Las cajas quedan por celda: la frase de la celda se marca completa.
        assert locate(result.boxes, "Autoriza las compras")[1]
        assert not locate(source.boxes, "Autoriza las compras")[1]

    def test_an_amount_cut_by_its_cell_is_one_number(self) -> None:
        source = page(
            *grid(["Puesto", "Monto"]),
            ("Gerencia", 72, 120),
            ("$150,000.0", 222, 120),
            ("0", 222, 132),
            *grid(["Dirección", "$900.00"], top=152),
        )
        assert rows_of(with_tables(source).text)[1] == ["Gerencia", "$150,000.00"]

    def test_the_currency_sign_belongs_to_its_amount(self) -> None:
        source = page(
            *grid(["Concepto", "Monto"]),
            *[("Hospedaje", 72, 120), ("$", 222, 120), ("2,200", 260, 120)],
            *[("Alimentos", 72, 140), ("$", 222, 140), ("750", 270, 140)],
        )
        assert rows_of(with_tables(source).text)[1:] == [
            ["Hospedaje", "$ 2,200"],
            ["Alimentos", "$ 750"],
        ]

    def test_a_header_with_an_empty_corner(self) -> None:
        rows = (["", "2025", "2026"], ["Legal", "8", "9"], ["Compras", "3", "4"])
        assert rows_of(with_tables(page(*grid(*rows))).text) == list(rows)

    def test_a_header_in_two_levels(self) -> None:
        source = page(
            *[("Puesto", 72, 80), ("Nacional", 172, 80), ("Internacional", 372, 80)],
            *grid(
                ["", "Mínimo", "Máximo", "Mínimo", "Máximo"],
                ["Analista", "100", "200", "300", "400"],
                ["Gerencia", "500", "600", "700", "800"],
                width=100,
            ),
        )
        assert rows_of(with_tables(source).text)[0] == [
            "Puesto",
            "Nacional Mínimo",
            "Nacional Máximo",
            "Internacional Mínimo",
            "Internacional Máximo",
        ]

    def test_two_tables_on_a_page(self) -> None:
        levels = (["Nivel", "Sueldo"], ["N1", "14,500"], ["N2", "21,000"])
        source = page(
            *grid(*EXPENSES), ("Sueldos de 2026 por nivel", 72, 170), *grid(*levels, top=190)
        )
        text = with_tables(source).text
        assert rows_of(text) == [*EXPENSES, *levels]
        assert "Sueldos de 2026 por nivel" in text.split("\n")

    def test_a_subtitle_is_part_of_its_table(self) -> None:
        rows = (EXPENSES[0], ["Viajes en grupo", "", ""], *EXPENSES[1:])
        assert rows_of(with_tables(page(*grid(*rows))).text) == list(rows)

    def test_a_title_further_down_starts_another_table(self) -> None:
        levels = (["Nivel", "Mínimo", "Máximo"], ["N1", "14,500", "18,900"])
        source = page(*grid(*EXPENSES), ("Sueldos por nivel", 72, 175), *grid(*levels, top=195))
        assert "Sueldos por nivel" in with_tables(source).text.split("\n")

    def test_a_bar_inside_a_cell_does_not_add_columns(self) -> None:
        rows = (["Clave", "Área"], ["A|1", "Legal"], ["A|2", "Compras"])
        assert rows_of(with_tables(page(*grid(*rows))).text)[1] == ["A/1", "Legal"]


class TestNotATable:
    @pytest.mark.parametrize(
        "texts",
        [
            pytest.param(
                [("Esta es una línea de texto", 72, 100), ("que sigue abajo.", 72, 114)],
                id="párrafo",
            ),
            pytest.param(
                grid(["•", "Firmar la baja"], ["•", "Devolver la credencial"], width=20),
                id="viñetas",
            ),
            pytest.param(
                grid(["1.", "Firmar la baja"], ["2.", "Devolver la credencial"], width=20),
                id="numerada",
            ),
            pytest.param(
                grid(["Objetivo ..........", "3"], ["Alcance ..........", "4"]), id="índice"
            ),
            pytest.param(grid(["Código: POL-1", "Versión 3"]), id="un solo renglón"),
            pytest.param(
                [
                    *[(f"renglón {i} de la izquierda", 72, 100 + 14 * i) for i in range(6)],
                    *[(f"renglón {i} de la derecha", 320, 100 + 14 * i) for i in range(6)],
                ],
                id="dos columnas",
            ),
            pytest.param(
                grid(
                    ["La persona que solicita debe", "Los anexos se entregan en el"],
                    ["entregar el informe completo", "archivo de control interno y"],
                    ["a la dirección antes del mes", "se guardan durante cinco años"],
                    pitch=14,
                    width=250,
                ),
                id="dos columnas dibujadas renglón por renglón",
            ),
        ],
    )
    def test_is_left_as_it_was(self, texts: list[Text]) -> None:
        source = page(*texts)
        assert with_tables(source) == source

    def test_bold_words_do_not_make_columns(self) -> None:
        source = page(
            *[("Se", 72, 100), ("debe", 85, 100), ("firmar la baja.", 108, 100)],
            *[("No", 72, 114), ("se", 85, 114), ("aceptan copias.", 98, 114)],
        )
        assert with_tables(source) == source

    @pytest.mark.parametrize(
        "method", [ExtractionMethod.OCR, ExtractionMethod.MARKDOWN, ExtractionMethod.DOCX_TEXT]
    )
    def test_only_pages_with_layout(self, method: str) -> None:
        source = page(*grid(*EXPENSES), method=method)
        assert with_tables(source) is source

    def test_text_that_does_not_match_its_boxes_is_not_touched(self) -> None:
        source = page(*grid(*EXPENSES))
        broken = ExtractedPage(1, "Otro texto", source.method, WIDTH, HEIGHT, source.boxes)
        assert with_tables(broken) is not None
        assert with_tables(broken).text == "Otro texto"

    def test_a_page_without_boxes(self) -> None:
        source = ExtractedPage(1, "", ExtractionMethod.PDF_TEXT, WIDTH, HEIGHT)
        assert with_tables(source) == source


class TestAfterwards:
    def test_the_table_is_one_block_under_its_heading(self) -> None:
        source = page(
            ("2. Topes diarios", 72, 80), *grid(*EXPENSES), ("Los topes son por persona.", 72, 170)
        )
        blocks = blocks_from(clean([with_tables(source)]))
        assert [block.kind for block in blocks] == [Kind.HEADING, Kind.TABLE, Kind.PARAGRAPH]

    def test_a_row_is_found_on_the_page(self) -> None:
        shown = with_tables(page(*grid(*EXPENSES)))
        row = "| Alimentos | 750 pesos | 70 dólares |"
        areas, whole = locate(shown.boxes, row)
        assert whole
        assert len(areas) == 1
        assert mark(shown.text, row) is not None

    def test_a_table_repeated_as_page_header_is_removed(self) -> None:
        pages = [
            with_tables(
                page(
                    *grid(["Código", "POL-1"], ["Versión", "3"], top=30),
                    (f"Texto propio de la hoja {'abc'[n]}.", 72, 300),
                    ("Otro renglón.", 72, 320),
                    ("Uno más.", 72, 340),
                    number=n + 1,
                )
            )
            for n in range(3)
        ]
        assert all(p.text.startswith("| Código | POL-1 |") for p in pages)
        assert clean(pages)[0].text.startswith("Texto propio de la hoja a.")


class TestWordWithoutLibreOffice:
    """El plan gratuito no tiene LibreOffice: las tablas se leen del propio Word."""

    @staticmethod
    def read(body: str) -> ExtractedPage:
        [result] = DocxTextExtractor().extract(io.BytesIO(docx_from(body)))
        return result

    def test_rows_and_columns_are_kept(self) -> None:
        result = self.read(
            paragraph("Topes diarios")
            + table(*[list[str | tuple[str, int]](row) for row in EXPENSES])
            + paragraph("Por persona.")
        )
        lines = result.text.split("\n")
        assert (lines[0], lines[-1]) == ("Topes diarios", "Por persona.")
        assert rows_of(result.text) == list(EXPENSES)
        assert [block.kind for block in blocks_from(clean([result]))] == [
            Kind.PARAGRAPH,
            Kind.TABLE,
            Kind.PARAGRAPH,
        ]

    def test_merged_and_missing_cells_keep_the_columns(self) -> None:
        result = self.read(
            table(
                ["Concepto", "Mínimo", "Máximo"],
                [("Viajes | grupo", 3)],
                ["Hospedaje", "100"],
                ["", "", ""],
            )
        )
        assert rows_of(result.text) == [
            ["Concepto", "Mínimo", "Máximo"],
            ["Viajes / grupo", "", ""],
            ["Hospedaje", "100", ""],
        ]

    def test_a_table_inside_a_cell_is_not_repeated(self) -> None:
        inner = table(["dentro 1", "dentro 2"], ["dentro 3", "dentro 4"])
        outer = table(["Uno", "Dos"], ["Tres", "AQUI"]).replace(paragraph("AQUI"), inner)
        result = self.read(outer)
        assert result.text.count("dentro 1") == 1
        assert rows_of(result.text)[1] == ["Tres", "dentro 1 dentro 2 dentro 3 dentro 4"]

    @pytest.mark.parametrize("rows", [[["Aviso", "Importante"]], [["Aviso"], ["Importante"]]])
    def test_a_box_around_text_is_not_a_table(
        self, rows: list[list[str | tuple[str, int]]]
    ) -> None:
        assert self.read(table(*rows)).text == "Aviso\nImportante"


CORPUS = [d for d in read_corpus().documents if d.format is Format.PDF]


@pytest.mark.parametrize("document", CORPUS, ids=lambda d: d.code)
def test_every_table_of_the_corpus(document: SourceDocument) -> None:
    """Con un PDF de verdad: las tablas salen iguales a su fuente y nada más se toma por tabla."""
    pages = PdfExtractor().extract(io.BytesIO(render(document)))
    for source, extracted in zip(document.pages, pages, strict=True):
        expected = [list(row) for b in source.blocks if b.kind == "table" for row in b.rows]
        result = with_tables(extracted)
        assert rows_of(result.text) == expected
        if not expected:
            assert result == extracted
