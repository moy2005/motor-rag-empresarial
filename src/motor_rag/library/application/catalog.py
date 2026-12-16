"""Qué documentos ve cada persona en la biblioteca."""

from uuid import UUID

from motor_rag.access.api import AccessScope, DocumentAccessPolicy
from motor_rag.library.application.ports import Library
from motor_rag.library.domain.documents import DocumentRow

RECENT_LIMIT = 50


def recent_documents(actor: AccessScope, *, library: Library) -> list[DocumentRow]:
    """Debe correr dentro de `acting_as`: la política filtra la consulta y la base lo confirma."""
    visible = DocumentAccessPolicy.list_filter(actor)
    if visible.read.is_empty:
        return []
    return library.recent(visible, RECENT_LIMIT)


def editable_departments(actor: AccessScope) -> frozenset[UUID]:
    """Departamentos donde la persona puede subir documentos."""
    return frozenset(
        department_id
        for department_id in actor.department_ids
        if DocumentAccessPolicy.can_edit_documents(actor, department_id)
    )
