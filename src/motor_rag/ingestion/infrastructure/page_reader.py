"""Páginas para el visor. Cada consulta filtra por las versiones que la persona puede leer."""

from uuid import UUID

from django.db.models import QuerySet
from django.db.models.expressions import RawSQL

from motor_rag.access.api import ReadFilter
from motor_rag.ingestion.domain.highlight import Area
from motor_rag.ingestion.domain.pages import ExtractedPage, TextBox
from motor_rag.ingestion.infrastructure.models import ChunkRegion, Page
from motor_rag.library.api import readable_versions_sql


def _readable(read: ReadFilter) -> RawSQL:
    sql, params = readable_versions_sql(read)
    return RawSQL(sql, params)  # noqa: S611 (SQL generado por el ORM, con sus parámetros)


class DjangoPageReader:
    def _pages(self, read: ReadFilter, version_id: UUID) -> QuerySet[Page]:
        return Page.objects.filter(version_id=version_id, version_id__in=_readable(read))

    def count(self, read: ReadFilter, version_id: UUID) -> int:
        return self._pages(read, version_id).count()

    def page(self, read: ReadFilter, version_id: UUID, number: int) -> ExtractedPage | None:
        row = self._pages(read, version_id).filter(page_number=number).first()
        if row is None:
            return None
        return ExtractedPage(
            number=row.page_number,
            text=row.text,
            method=row.extraction_method,
            width=row.width,
            height=row.height,
            boxes=tuple(TextBox(*box) for box in row.boxes),
        )

    def regions(self, read: ReadFilter, version_id: UUID, chunk_id: UUID) -> dict[int, Area]:
        rows = ChunkRegion.objects.filter(
            chunk_id=chunk_id, page__in=self._pages(read, version_id)
        ).values_list("page__page_number", "x0", "y0", "x1", "y1")
        return {number: Area(x0, y0, x1, y1) for number, x0, y0, x1, y1 in rows}
