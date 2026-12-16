"""Qué documentos ve cada persona en la biblioteca."""

from uuid import UUID

from motor_rag.access.api import AccessScope, DocumentAccessPolicy
from motor_rag.library.application.ports import Library
from motor_rag.library.domain.documents import DocumentResults, DocumentSearch

PAGE_SIZE = 50


def find_documents(
    actor: AccessScope, criteria: DocumentSearch, *, library: Library, page_size: int = PAGE_SIZE
) -> DocumentResults:
    """Debe correr dentro de `acting_as`: la política filtra la consulta y la base lo confirma.

    Los archivados solo los ve el responsable de su departamento, para restaurarlos o eliminarlos.
    """
    visible = DocumentAccessPolicy.list_filter(actor)
    if visible.read.is_empty:
        return DocumentResults([], None)
    archived_in: frozenset[UUID] = frozenset()
    if criteria.archived:
        archived_in = managed_departments(actor)
        if not archived_in:
            return DocumentResults([], None)
    rows = library.search(visible, criteria, page_size + 1, archived_in=archived_in)
    more = len(rows) > page_size
    rows = rows[:page_size]
    return DocumentResults(rows, rows[-1].id if more else None)


def tags_in_use(actor: AccessScope, *, library: Library) -> list[str]:
    visible = DocumentAccessPolicy.list_filter(actor)
    return [] if visible.read.is_empty else library.tags_in_use(visible)


def managed_departments(actor: AccessScope) -> frozenset[UUID]:
    """Departamentos donde la persona administra accesos y archivado."""
    return frozenset(
        department_id
        for department_id in actor.department_ids
        if DocumentAccessPolicy.can_manage_access(actor, department_id)
    )


def editable_departments(actor: AccessScope) -> frozenset[UUID]:
    """Departamentos donde la persona puede subir documentos."""
    return frozenset(
        department_id
        for department_id in actor.department_ids
        if DocumentAccessPolicy.can_edit_documents(actor, department_id)
    )
