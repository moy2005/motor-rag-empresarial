"""Quién puede leer y administrar qué. Es la única fuente de estas reglas en Python.

La base de datos aplica las mismas reglas de lectura con Row-Level Security
(`access_can_read`, ADR 0010). Una prueba compara ambas en todas las combinaciones.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from uuid import UUID

from motor_rag.access.domain.roles import DepartmentRole, Visibility


@dataclass(frozen=True, slots=True)
class AccessScope:
    """Lo que una persona puede hacer ahora: su estado y sus roles por departamento.

    Solo cuentan los departamentos no archivados. Una persona inactiva no tiene alcance.
    """

    user_id: UUID
    is_active: bool = True
    is_platform_admin: bool = False
    roles: Mapping[UUID, DepartmentRole] = field(default_factory=dict)

    def __post_init__(self) -> None:
        roles = dict(self.roles) if self.is_active else {}
        object.__setattr__(self, "roles", MappingProxyType(roles))

    @property
    def department_ids(self) -> frozenset[UUID]:
        return frozenset(self.roles)

    def role_in(self, department_id: UUID) -> DepartmentRole | None:
        return self.roles.get(department_id)


@dataclass(frozen=True, slots=True)
class DocumentFacts:
    """Datos de un documento que deciden quién lo lee.

    Los accesos ya vienen filtrados: solo los vigentes en este momento.
    """

    department_id: UUID
    visibility: Visibility
    archived: bool = False
    grant_user_ids: frozenset[UUID] = frozenset()
    grant_department_ids: frozenset[UUID] = frozenset()


@dataclass(frozen=True, slots=True)
class ReadFilter:
    """Condición de lectura lista para traducirse a una consulta.

    Un documento se puede leer si no está archivado y cumple alguna de estas:
    es de toda la organización; es de departamento y la persona es miembro;
    tiene un acceso para la persona o para uno de sus departamentos.
    """

    user_id: UUID | None
    department_ids: frozenset[UUID]

    @property
    def is_empty(self) -> bool:
        return self.user_id is None

    def matches(self, document: DocumentFacts) -> bool:
        if self.user_id is None or document.archived:
            return False
        return (
            document.visibility is Visibility.ORGANIZATION
            or (
                document.visibility is Visibility.DEPARTMENT
                and document.department_id in self.department_ids
            )
            or self.user_id in document.grant_user_ids
            or not self.department_ids.isdisjoint(document.grant_department_ids)
        )


class DocumentAccessPolicy:
    """Reglas de lectura y administración.

    El rol de plataforma no da acceso al contenido: administradores y auditores leen
    solo lo que les toca como miembros de un departamento o por un acceso explícito.
    """

    @staticmethod
    def read_filter(scope: AccessScope) -> ReadFilter:
        if not scope.is_active:
            return ReadFilter(user_id=None, department_ids=frozenset())
        return ReadFilter(user_id=scope.user_id, department_ids=scope.department_ids)

    @classmethod
    def can_read(cls, scope: AccessScope, document: DocumentFacts) -> bool:
        return cls.read_filter(scope).matches(document)

    @staticmethod
    def can_edit_documents(scope: AccessScope, department_id: UUID) -> bool:
        """Subir, versionar y reprocesar. No incluye leer los restringidos."""
        role = scope.role_in(department_id)
        return role is not None and role.at_least(DepartmentRole.EDITOR)

    @staticmethod
    def can_manage_members(scope: AccessScope, department_id: UUID) -> bool:
        if not scope.is_active:
            return False
        role = scope.role_in(department_id)
        return scope.is_platform_admin or role is DepartmentRole.MANAGER

    @staticmethod
    def can_manage_departments(scope: AccessScope) -> bool:
        return scope.is_active and scope.is_platform_admin
