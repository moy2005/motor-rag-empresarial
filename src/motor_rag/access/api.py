"""Interfaz pública del módulo. Otros módulos solo importan desde aquí."""

from uuid import UUID

from motor_rag.access.domain.policy import (
    AccessScope,
    DocumentAccessPolicy,
    DocumentFacts,
    ReadFilter,
)
from motor_rag.access.domain.roles import DepartmentRole, Visibility
from motor_rag.access.infrastructure.organization import DjangoOrganization
from motor_rag.access.infrastructure.rls import acting_as

__all__ = [
    "AccessScope",
    "DepartmentRole",
    "DocumentAccessPolicy",
    "DocumentFacts",
    "ReadFilter",
    "Visibility",
    "acting_as",
    "scope_for",
]

_organization = DjangoOrganization()


def scope_for(user_id: UUID) -> AccessScope:
    """Alcance vigente de la persona. Se calcula en cada petición: no se guarda en sesión."""
    return _organization.scope_for(user_id)
