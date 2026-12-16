"""Interfaz pública del módulo. Otros módulos solo importan desde aquí."""

from collections.abc import Iterable
from uuid import UUID

from motor_rag.access.domain.policy import (
    AccessScope,
    DocumentAccessPolicy,
    DocumentFacts,
    ListFilter,
    ReadFilter,
)
from motor_rag.access.domain.roles import DepartmentRole, Visibility
from motor_rag.access.infrastructure.models import Department
from motor_rag.access.infrastructure.organization import DjangoOrganization
from motor_rag.access.infrastructure.rls import acting_as

__all__ = [
    "AccessScope",
    "DepartmentRole",
    "DocumentAccessPolicy",
    "DocumentFacts",
    "ListFilter",
    "ReadFilter",
    "Visibility",
    "acting_as",
    "department_names",
    "scope_for",
]

_organization = DjangoOrganization()


def scope_for(user_id: UUID) -> AccessScope:
    """Alcance vigente de la persona. Se calcula en cada petición: no se guarda en sesión."""
    return _organization.scope_for(user_id)


def department_names(department_ids: Iterable[UUID]) -> dict[UUID, str]:
    """Nombres para mostrar, incluidos los archivados."""
    return dict(Department.objects.filter(id__in=set(department_ids)).values_list("id", "name"))
