"""Ubicar la frase citada en el texto y en las líneas de la página."""

import pytest

from motor_rag.ingestion.domain.highlight import Area, locate, mark
from motor_rag.ingestion.domain.pages import TextBox


def line(text: str, row: int, x0: float = 0.1, x1: float = 0.9) -> TextBox:
    return TextBox(text, x0, row / 10, x1, row / 10 + 0.05)


class TestMark:
    def test_includes_the_closing_sign(self) -> None:
        text = "Antes. Se pide con 5 días. Después."
        found = mark(text, "Se pide con 5 días")
        assert found is not None
        assert text[slice(*found)] == "Se pide con 5 días."

    def test_ignores_hyphens_line_breaks_and_case(self) -> None:
        text = "El REEM-\nbolso  tarda\ntres días."
        found = mark(text, "El reembolso tarda tres días.")
        assert found is not None
        assert text[slice(*found)] == text

    @pytest.mark.parametrize("passage", ["No está", "", "¡!"])
    def test_nothing_to_mark(self, passage: str) -> None:
        assert mark("Otra cosa.", passage) is None


class TestLocate:
    def test_only_the_cited_part_of_a_line(self) -> None:
        areas, whole = locate([line("aaaa bbbb", 1, 0.0, 0.9)], "bbbb")
        assert whole
        [area] = areas
        assert area.x0 == pytest.approx(0.5)
        assert area.x1 == pytest.approx(0.9)

    def test_a_sentence_in_two_lines_gives_two_areas(self) -> None:
        boxes = [line("Título", 1), line("Se pide al", 2), line("menos antes.", 3)]
        areas, whole = locate(boxes, "Se pide al menos antes.")
        assert whole
        assert [a.y0 for a in areas] == [0.2, 0.3]

    def test_pieces_of_the_same_line_are_joined(self) -> None:
        boxes = [line("Se pide", 1, 0.1, 0.4), line("al menos", 1, 0.42, 0.8)]
        areas, _ = locate(boxes, "Se pide al menos")
        assert areas == (Area(0.1, 0.1, 0.8, 0.15000000000000002),)

    def test_a_repeated_sentence_is_the_one_inside_the_chunk(self) -> None:
        boxes = [line("Entrega a tiempo.", 1), line("Entrega a tiempo.", 6)]
        areas, _ = locate(boxes, "Entrega a tiempo.", Area(0, 0.5, 1, 1))
        assert [a.y0 for a in areas] == [0.6]

    def test_a_sentence_cut_by_the_page_marks_the_lines_it_has(self) -> None:
        boxes = [line("Otra cosa distinta", 1), line("Quien viaja puede solicitar", 8)]
        areas, whole = locate(boxes, "Quien viaja puede solicitar un anticipo de viáticos.")
        assert not whole
        assert [a.y0 for a in areas] == [0.8]

    def test_short_lines_do_not_match_by_chance(self) -> None:
        assert locate([line("de", 1)], "Un anticipo de viáticos.") == ((), False)

    def test_without_letters_there_is_nothing(self) -> None:
        assert locate([line("algo", 1)], "—") == ((), False)
