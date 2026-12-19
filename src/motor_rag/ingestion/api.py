"""Interfaz pública del módulo. Otros módulos solo importan desde aquí."""

from uuid import UUID

from motor_rag.access.api import DocumentAccessPolicy, acting_as, scope_for
from motor_rag.ingestion.application.viewer import PageImageUnavailableError, PageView
from motor_rag.ingestion.application.viewer import view_page as _view_page
from motor_rag.ingestion.domain.highlight import Area
from motor_rag.ingestion.infrastructure.page_images import StoredPageImages, renderer
from motor_rag.ingestion.infrastructure.page_reader import DjangoPageReader
from motor_rag.library.api import readable_version_file

__all__ = [
    "Area",
    "PageImageUnavailableError",
    "PageView",
    "page_image",
    "view_page",
]


def view_page(
    user_id: UUID, version_id: UUID, *, chunk_id: UUID, passage: str, number: int | None = None
) -> PageView | None:
    """Una página con la frase marcada, si esa persona puede leer la versión y es la vigente."""
    with acting_as(user_id):
        read = DocumentAccessPolicy.read_filter(scope_for(user_id))
        return _view_page(
            DjangoPageReader(),
            read,
            version_id,
            chunk_id=chunk_id,
            passage=passage,
            number=number,
        )


def page_image(user_id: UUID, version_id: UUID, number: int) -> bytes | None:
    """PNG de una página. None si esa persona no la puede leer o no existe.

    Lanza `PageImageUnavailableError` si no se pudo dibujar. Dibujar tarda: va después de
    comprobar el permiso y fuera de la transacción.
    """
    with acting_as(user_id):
        read = DocumentAccessPolicy.read_filter(scope_for(user_id))
        page = DjangoPageReader().page(read, version_id, number)
        file = readable_version_file(read, version_id)
    if page is None or file is None:
        return None
    if not page.width or not page.height:
        raise PageImageUnavailableError
    return StoredPageImages(renderer()).image(file, number)
