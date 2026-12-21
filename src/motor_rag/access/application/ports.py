from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol
from uuid import UUID

from motor_rag.access.domain.organization import DepartmentRules
from motor_rag.access.domain.policy import AccessScope
from motor_rag.access.domain.roles import DepartmentRole


@dataclass(frozen=True, slots=True)
class DepartmentInfo:
    id: UUID
    name: str
    slug: str
    rules: DepartmentRules = field(default_factory=DepartmentRules)


@dataclass(frozen=True, slots=True)
class DepartmentRow:
    id: UUID
    name: str
    members: int
    managers: int


@dataclass(frozen=True, slots=True)
class MemberRow:
    user_id: UUID
    full_name: str
    email: str
    role: DepartmentRole
    is_active: bool


class Organization(Protocol):
    def list_departments(self, only: frozenset[UUID] | None) -> list[DepartmentRow]:
        """No archivados, por nombre. `only` limita a esos departamentos."""

    def list_members(self, department_id: UUID) -> list[MemberRow]: ...

    def active_person_by_email(self, email: str) -> UUID | None: ...

    def scope_for(self, user_id: UUID) -> AccessScope: ...

    def find_department(self, department_id: UUID) -> DepartmentInfo | None:
        """Solo departamentos no archivados."""

    def name_taken(self, name: str, slug: str, *, except_id: UUID | None = None) -> bool: ...

    def create_department(self, name: str, slug: str) -> DepartmentInfo: ...

    def rename_department(self, department_id: UUID, name: str, slug: str) -> None: ...

    def set_rules(self, department_id: UUID, rules: DepartmentRules) -> None: ...

    def archive_department(self, department_id: UUID, now: datetime) -> None: ...

    def role_of(self, user_id: UUID, department_id: UUID) -> DepartmentRole | None: ...

    def set_role(self, user_id: UUID, department_id: UUID, role: DepartmentRole) -> None: ...

    def remove_member(self, user_id: UUID, department_id: UUID) -> bool: ...

    def is_active_person(self, user_id: UUID) -> bool: ...
