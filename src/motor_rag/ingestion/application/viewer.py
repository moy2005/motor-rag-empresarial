"""Ver una página de un documento con una frase marcada (ADR 0022).

Los puertos reciben el filtro de lectura y lo aplican en el SQL; RLS lo repite. Debe correr
dentro de `acting_as`.
"""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from motor_rag.access.api import ReadFilter
from motor_rag.ingestion.domain.highlight import Area, locate, mark
from motor_rag.ingestion.domain.pages import ExtractedPage


class PageImageUnavailableError(Exception):
    """No hay imagen de esa página ahora: se muestra su texto."""


class PageReader(Protocol):
    def count(self, read: ReadFilter, version_id: UUID) -> int:
        """Cuántas páginas tiene. Cero si la persona no la puede leer o ya no es la vigente."""
        ...

    def page(self, read: ReadFilter, version_id: UUID, number: int) -> ExtractedPage | None: ...

    def regions(self, read: ReadFilter, version_id: UUID, chunk_id: UUID) -> dict[int, Area]:
        """Por página, la zona que ocupa el fragmento. Vacío si no tiene coordenadas."""
        ...


@dataclass(frozen=True, slots=True)
class PageView:
    version_id: UUID
    number: int
    total: int
    text: str
    # Puntos del PDF. None en Markdown y en Word leído sin LibreOffice: solo hay texto.
    size: tuple[float, float] | None
    areas: tuple[Area, ...]  # dónde está la frase en la imagen
    marked: tuple[int, int] | None  # dónde está en el texto
    cited_number: int  # la página donde empieza la frase

    @property
    def is_cited(self) -> bool:
        return self.number == self.cited_number


def _score(page: ExtractedPage, passage: str, near: Area | None) -> tuple[bool, int]:
    areas, whole = locate(page.boxes, passage, near)
    return whole or mark(page.text, passage) is not None, len(areas)


def _cited(
    pages: PageReader,
    read: ReadFilter,
    version_id: UUID,
    passage: str,
    regions: dict[int, Area],
    total: int,
) -> int:
    """La página de la frase: la que la tiene completa o, si se parte en dos, la que más tiene.
    Sin coordenadas del fragmento se busca en todas."""
    best, best_lines = min(regions, default=1), 0
    for number in sorted(regions) or range(1, total + 1):
        page = pages.page(read, version_id, number)
        if page is None:
            continue
        whole, lines = _score(page, passage, regions.get(number))
        if whole:
            return number
        if lines > best_lines:
            best, best_lines = number, lines
    return best


def view_page(
    pages: PageReader,
    read: ReadFilter,
    version_id: UUID,
    *,
    chunk_id: UUID,
    passage: str,
    number: int | None = None,
) -> PageView | None:
    """La página pedida, o la de la frase. None si no existe o no se puede leer."""
    total = pages.count(read, version_id)
    if total == 0:
        return None
    regions = pages.regions(read, version_id, chunk_id)
    cited = _cited(pages, read, version_id, passage, regions, total)
    shown = cited if number is None else number
    page = pages.page(read, version_id, shown)
    if page is None:
        return None
    # Solo se marca donde está el fragmento: la misma frase en otra página no es la cita.
    here = shown in regions or shown == cited
    return PageView(
        version_id=version_id,
        number=shown,
        total=total,
        text=page.text,
        size=(page.width, page.height) if page.width and page.height else None,
        areas=locate(page.boxes, passage, regions.get(shown))[0] if here else (),
        marked=mark(page.text, passage) if here else None,
        cited_number=cited,
    )
