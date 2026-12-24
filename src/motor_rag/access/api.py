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
from motor_rag.access.infrastructure.models import Department, Membership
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
    "active_departments",
    "active_person_by_email",
    "department_names",
    "departments_by_slug",
    "ensure_department",
    "ensure_role",
    "scope_for",
    "writing_blocked",
]

_organization = DjangoOrganization()


def scope_for(user_id: UUID) -> AccessScope:
    """Alcance vigente de la persona. Se calcula en cada petición: no se guarda en sesión."""
    return _organization.scope_for(user_id)


def department_names(department_ids: Iterable[UUID]) -> dict[UUID, str]:
    """Nombres para mostrar, incluidos los archivados."""
    return dict(Department.objects.filter(id__in=set(department_ids)).values_list("id", "name"))


def departments_by_slug(slugs: Iterable[str]) -> dict[str, UUID]:
    """Los vigentes con esos identificadores."""
    rows = Department.objects.filter(slug__in=set(slugs), archived_at__isnull=True)
    return dict(rows.values_list("slug", "id"))


def writing_blocked() -> frozenset[UUID]:
    """Departamentos cuyo texto no puede ir al modelo que escribe (ADR 0030), archivados
    incluidos: sus documentos pueden seguir citados."""
    rows = Department.objects.filter(writing_allowed=False).values_list("id", flat=True)
    return frozenset(rows)


def active_departments() -> list[tuple[UUID, str]]:
    """Departamentos vigentes, por nombre, para elegir a quién compartir."""
    rows = Department.objects.filter(archived_at__isnull=True).order_by("name")
    return list(rows.values_list("id", "name"))


def active_person_by_email(email: str) -> UUID | None:
    """La persona activa con ese correo, o `None`."""
    return _organization.active_person_by_email(email)


def ensure_department(name: str, slug: str) -> tuple[UUID, bool]:
    """Para cargar datos de prueba: el departamento con ese identificador y si es nuevo."""
    department, created = Department.objects.get_or_create(slug=slug, defaults={"name": name})
    return department.id, created


def ensure_role(user_id: UUID, department_id: UUID, role: DepartmentRole) -> None:
    """Para cargar datos de prueba: deja a la persona con ese rol en el departamento."""
    Membership.objects.update_or_create(
        user_id=user_id, department_id=department_id, defaults={"role": role.value}
    )
