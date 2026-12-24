"""Limpieza y fragmentación: reglas del dominio con un contador de palabras, y el
tokenizador real de bge-m3 donde importa contar bien."""

import pytest
from django.conf import settings
from tokenizers import Tokenizer

from motor_rag.ingestion.domain.chunking import (
    ChunkingProfile,
    blocks_from,
    default_profile,
    is_plain_heading,
    locate,
    sentences,
    split,
)
from motor_rag.ingestion.domain.cleaning import CleanPage, clean
from motor_rag.ingestion.domain.pages import ExtractedPage, ExtractionMethod, TextBox
from motor_rag.ingestion.infrastructure.tokens import BgeM3Tokens, token_counter

PDF = ExtractionMethod.PDF_TEXT
MD = ExtractionMethod.MARKDOWN


class Words:
    def count(self, text: str) -> int:
        return len(text.split())

    def windows(self, text: str, size: int) -> list[str]:
        words = text.split()
        return [" ".join(words[i : i + size]) for i in range(0, len(words), size)]


def page(number: int, text: str, method: str = PDF) -> ExtractedPage:
    return ExtractedPage(number, text, method, 612, 792)


def words(n: int, start: int = 0) -> str:
    return " ".join(f"w{i}" for i in range(start, start + n))


BODY = {
    1: "Objetivo.\nRegular los viajes.\nAplica a todos.",
    2: "Alcance.\nPersonal de base.\nY de confianza.",
    3: "Viáticos.\nSe comprueban.\nEn diez días.",
    4: "Sanciones.\nSegún el reglamento.\nVigente.",
}

# ---- Limpieza -----------------------------------------------------------------------------


class TestCleaning:
    def test_repeated_header_and_footer_are_removed(self) -> None:
        pages = [
            page(n, f"ACME S.A. Manual interno\n{BODY[n]}\nConfidencial - página {n} de 4")
            for n in range(1, 5)
        ]
        cleaned = clean(pages)
        assert [p.text for p in cleaned] == [BODY[n] for n in range(1, 5)]

    def test_short_documents_keep_their_edges(self) -> None:
        cleaned = clean([page(1, "Título\nTexto."), page(2, "Título\nOtro.")])
        assert cleaned[0].text == "Título\nTexto."

    def test_lone_page_numbers_go_away(self) -> None:
        [cleaned] = clean([page(1, "Texto.\n\n  - 7 -  ")])
        assert cleaned.text == "Texto."

    def test_numbers_inside_the_text_stay(self) -> None:
        [cleaned] = clean([page(1, "Primera línea.\n2025\nÚltima línea.")])
        assert "2025" in cleaned.text

    def test_hyphenated_words_are_joined(self) -> None:
        [cleaned] = clean([page(1, "Los viáticos se com-\nprueban en diez días.")])
        assert cleaned.text == "Los viáticos se comprueban en diez días."

    def test_hyphen_before_a_capital_stays(self) -> None:
        [cleaned] = clean([page(1, "Norma ISO-\nNOM vigente.")])
        assert cleaned.text == "Norma ISO-\nNOM vigente."


# ---- Bloques ------------------------------------------------------------------------------


class TestBlocks:
    @pytest.mark.parametrize(
        "line", ["1. Objetivo", "2.3 Alcance", "CAPÍTULO II", "Artículo 5", "DISPOSICIONES"]
    )
    def test_plain_headings(self, line: str) -> None:
        assert is_plain_heading(line)

    @pytest.mark.parametrize(
        "line",
        [
            "Los viáticos se comprueban.",
            "ok",
            "2025 fue un año,",
            "5 días hábiles antes del viaje. El anticipo cubre",
            "artículo 47 de la ley y las demás",
        ],
    )
    def test_plain_text_is_not_a_heading(self, line: str) -> None:
        assert not is_plain_heading(line)

    def test_pdf_lines_join_until_a_sentence_closes(self) -> None:
        blocks = blocks_from(
            [CleanPage(1, "Los viáticos se\ncomprueban a tiempo.\nOtro párrafo.", PDF)]
        )
        assert [b.text for b in blocks] == ["Los viáticos se comprueban a tiempo.", "Otro párrafo."]

    def test_a_line_that_starts_with_a_number_does_not_cut_the_sentence(self) -> None:
        text = "2. Anticipo\nSe pide al menos\n5 días hábiles antes del viaje. Cubre\nel gasto."
        blocks = blocks_from([CleanPage(1, text, PDF)])
        assert [b.text for b in blocks] == [
            "2. Anticipo",
            "Se pide al menos 5 días hábiles antes del viaje. Cubre el gasto.",
        ]

    def test_markdown_headings_tables_and_paragraphs(self) -> None:
        text = "# Guía\n\nUno\ndos.\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n## Parte\nFin."
        kinds = [(b.kind.value, b.level) for b in blocks_from([CleanPage(1, text, MD)])]
        assert kinds == [
            ("heading", 1),
            ("paragraph", 0),
            ("table", 0),
            ("heading", 2),
            ("paragraph", 0),
        ]

    def test_sentences(self) -> None:
        assert sentences("Uno. Dos? «Tres» sigue. 4 puntos.") == [
            "Uno.",
            "Dos?",
            "«Tres» sigue.",
            "4 puntos.",
        ]


# ---- Fragmentos ---------------------------------------------------------------------------

SMALL = ChunkingProfile("test", 20, 5, "palabras")


class TestChunks:
    def test_profile_rejects_overlap_as_big_as_the_chunk(self) -> None:
        with pytest.raises(ValueError, match="20"):
            ChunkingProfile("x", 20, 20, "t")

    def test_default_profile(self) -> None:
        profile = default_profile()
        assert (profile.max_tokens, profile.overlap_tokens) == (500, 75)

    def test_no_chunk_passes_the_limit(self) -> None:
        text = " ".join(f"Oración {i} con varias palabras más." for i in range(40))
        chunks = split([CleanPage(1, text, PDF)], SMALL, Words())
        assert len(chunks) > 3
        assert all(c.token_count <= SMALL.max_tokens for c in chunks)
        assert [c.index for c in chunks] == list(range(len(chunks)))

    def test_consecutive_chunks_overlap(self) -> None:
        text = " ".join(f"Frase número {i} aquí." for i in range(30))
        first, second, *_ = split([CleanPage(1, text, PDF)], SMALL, Words())
        assert first.content.split(". ")[-1] in second.content

    def test_a_long_sentence_is_cut_by_tokens(self) -> None:
        chunks = split([CleanPage(1, words(50) + ".", PDF)], SMALL, Words())
        assert all(c.token_count <= SMALL.max_tokens for c in chunks)
        assert "w0" in chunks[0].content
        assert "w49." in chunks[-1].content

    def test_sections_are_never_mixed(self) -> None:
        text = "1. Objetivo\nPrimero breve.\n2. Alcance\nSegundo breve."
        chunks = split([CleanPage(1, text, PDF)], SMALL, Words())
        assert [(c.heading_path, c.content) for c in chunks] == [
            (("1. Objetivo",), "Primero breve."),
            (("2. Alcance",), "Segundo breve."),
        ]

    def test_heading_path_follows_levels(self) -> None:
        text = "# Manual\n## Viajes\nTexto uno.\n## Compras\nTexto dos."
        chunks = split([CleanPage(1, text, MD)], SMALL, Words())
        assert [c.heading_path for c in chunks] == [("Manual", "Viajes"), ("Manual", "Compras")]

    def test_a_table_that_fits_stays_whole(self) -> None:
        table = "| ciudad | tarifa |\n|---|---|\n| CDMX | 1 |\n| GDL | 2 |"
        [chunk] = split([CleanPage(1, table, MD)], SMALL, Words())
        assert chunk.content == table

    def test_a_big_table_repeats_its_header(self) -> None:
        rows = "\n".join(f"| ciudad{i} | tarifa {i} |" for i in range(20))
        table = f"| ciudad | tarifa |\n|---|---|\n{rows}"
        chunks = split([CleanPage(1, table, MD)], SMALL, Words())
        assert len(chunks) > 1
        assert all(c.content.startswith("| ciudad | tarifa |\n|---|---|") for c in chunks)
        assert all(c.token_count <= SMALL.max_tokens for c in chunks)
        body = [r for c in chunks for r in c.content.split("\n")[2:]]
        assert body == rows.split("\n")

    def test_a_chunk_remembers_its_pages(self) -> None:
        pages = [CleanPage(1, "Inicio en la uno.", PDF), CleanPage(2, "Sigue en la dos.", PDF)]
        [chunk] = split(pages, SMALL, Words())
        assert chunk.parts == ((1, "Inicio en la uno."), (2, "Sigue en la dos."))

    def test_empty_document_has_no_chunks(self) -> None:
        assert split([CleanPage(1, "", PDF)], SMALL, Words()) == []


class TestLocate:
    def test_region_covers_the_boxes_of_the_chunk(self) -> None:
        pages = [CleanPage(1, "Los viáticos se comprueban en diez días.", PDF)]
        [chunk] = split(pages, SMALL, Words())
        boxes = (
            TextBox("Los viáticos se com-", 0.1, 0.2, 0.8, 0.25),
            TextBox("prueban en diez días.", 0.1, 0.25, 0.6, 0.3),
            TextBox("Otra cosa distinta", 0.1, 0.5, 0.9, 0.55),
        )
        [region] = locate(chunk, lambda n: boxes if n == 1 else ())
        assert (region.page, region.x0, region.y0, region.x1, region.y1) == (1, 0.1, 0.2, 0.8, 0.3)

    def test_pages_without_boxes_have_no_region(self) -> None:
        [chunk] = split([CleanPage(1, "Texto suelto.", MD)], SMALL, Words())
        assert locate(chunk, lambda _: ()) == []


# ---- Tokenizador real ---------------------------------------------------------------------


# Lo que separa a un conteo aproximado de uno igual al del modelo.
TRICKY = [
    "",
    "   ",
    "Los viáticos se comprueban en 10 días hábiles; máximo $1,234.50 (MX-2024/0001).",
    "línea uno\n\n\tdos  tres",
    "ﬁn ½ Ⅳ \uff46\uff55\uff4c\uff4c e\u0301 ñ n\u0303 İstanbul",
    "\u00ad\u200b oculto \x00 z",
    "日本語のテキストを数えます。Привет, как дела? مرحبا بالعالم",
    "🎉🎉 hola 👩‍👩‍👧 fin",
    "𓀀𓀁𓀂 x 𓀀 ▁ 𓀁𓀁a𓀁",
    "supercalifragilisticoespialidoso" * 20,
]


@pytest.fixture(scope="module")
def original() -> Tokenizer:
    tokenizer = Tokenizer.from_file(str(settings.TOKENIZER_PATH))
    tokenizer.no_truncation()
    tokenizer.no_padding()
    return tokenizer


class TestBgeM3:
    def test_counts_like_the_model(self) -> None:
        counter = token_counter()
        assert counter.count("Los viáticos se comprueban en 10 días hábiles.") == 15
        assert counter.count("") == 0

    def test_windows_keep_every_character(self) -> None:
        counter = token_counter()
        text = "Los viáticos se comprueban en diez días hábiles. " * 30
        pieces = counter.windows(text, 50)
        assert "".join(pieces) == text
        assert all(counter.count(piece) <= 51 for piece in pieces)

    def test_real_chunks_stay_under_500_tokens(self) -> None:
        text = "\n".join(
            f"La cláusula {i} obliga a comprobar los gastos a tiempo." for i in range(400)
        )
        chunks = split([CleanPage(1, text, PDF)], default_profile(), token_counter())
        assert len(chunks) > 5
        assert all(c.token_count <= 500 for c in chunks)

    @pytest.mark.parametrize("text", TRICKY)
    def test_matches_the_original_tokenizer(self, text: str, original: Tokenizer) -> None:
        expected = original.encode(text, add_special_tokens=False).offsets
        assert token_counter().offsets(text) == expected
        assert token_counter().count(text) == len(expected)

    def test_missing_file_says_how_to_get_it(self, tmp_path: object) -> None:
        from pathlib import Path

        with pytest.raises(RuntimeError, match="fetch_tokenizer"):
            BgeM3Tokens(Path(str(tmp_path)) / "no.json")
