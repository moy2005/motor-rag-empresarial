"""Qué página se muestra y cuándo se marca la frase."""

from uuid import UUID, uuid4

from motor_rag.access.api import ReadFilter
from motor_rag.ingestion.application.viewer import PageView, view_page
from motor_rag.ingestion.domain.highlight import Area
from motor_rag.ingestion.domain.pages import ExtractedPage, TextBox

READ = ReadFilter(user_id=uuid4(), department_ids=frozenset())
WHOLE = Area(0, 0, 1, 1)


class Pages:
    def __init__(self, texts: list[str], regions: dict[int, Area], *, size: bool = True) -> None:
        self._regions = regions
        self._pages = {
            number: ExtractedPage(
                number,
                text,
                "pdf-text" if size else "markdown",
                612 if size else None,
                792 if size else None,
                (TextBox(text, 0.1, 0.1, 0.9, 0.2),) if size else (),
            )
            for number, text in enumerate(texts, start=1)
        }

    def count(self, read: ReadFilter, version_id: UUID) -> int:
        return len(self._pages)

    def page(self, read: ReadFilter, version_id: UUID, number: int) -> ExtractedPage | None:
        return self._pages.get(number)

    def regions(self, read: ReadFilter, version_id: UUID, chunk_id: UUID) -> dict[int, Area]:
        return self._regions


def view(pages: Pages, passage: str, number: int | None = None) -> PageView | None:
    return view_page(pages, READ, uuid4(), chunk_id=uuid4(), passage=passage, number=number)


def test_opens_the_page_of_the_chunk_that_has_the_sentence() -> None:
    pages = Pages(["Uno.", "Dos.", "La frase buscada."], {2: WHOLE, 3: WHOLE})
    page = view(pages, "La frase buscada.")
    assert page is not None
    assert (page.number, page.total, page.is_cited) == (3, 3, True)
    assert page.areas
    assert page.marked == (0, 17)


def test_another_page_keeps_the_way_back_and_marks_nothing() -> None:
    pages = Pages(["La frase buscada.", "La frase buscada."], {1: WHOLE})
    page = view(pages, "La frase buscada.", number=2)
    assert page is not None
    assert (page.number, page.cited_number, page.is_cited) == (2, 1, False)
    assert page.areas == ()
    assert page.marked is None


def test_a_sentence_split_between_pages_opens_where_it_is_found() -> None:
    pages = Pages(["Nada que ver aquí", "Quien viaja puede solicitar"], {1: WHOLE, 2: WHOLE})
    page = view(pages, "Quien viaja puede solicitar un anticipo.")
    assert page is not None
    assert page.number == 2
    assert page.areas
    assert page.marked is None


def test_without_coordinates_it_looks_in_the_text() -> None:
    page = view(Pages(["Uno.", "La frase."], {}, size=False), "La frase.")
    assert page is not None
    assert (page.number, page.size, page.areas, page.marked) == (2, None, (), (0, 9))


def test_unreadable_or_missing_page() -> None:
    assert view(Pages([], {}), "x") is None
    assert view(Pages(["Uno."], {1: WHOLE}), "Uno.", number=9) is None
    assert view(Pages(["Uno."], {1: WHOLE}), "Uno.", number=0) is None
