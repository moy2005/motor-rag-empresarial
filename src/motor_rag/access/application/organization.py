"""Departamentos y membresías. Cada cambio queda en la bitácora en la misma transacción."""

from datetime import datetime
from uuid import UUID

from motor_rag.access.application.ports import (
    DepartmentInfo,
    DepartmentRow,
    MemberRow,
    Organization,
)
from motor_rag.access.domain.organization import (
    Actions,
    DepartmentExistsError,
    DepartmentNotFoundError,
    DepartmentRules,
    InvalidDepartmentNameError,
    PersonNotFoundError,
    clean_name,
    slugify,
)
from motor_rag.access.domain.policy import AccessScope, DocumentAccessPolicy
from motor_rag.access.domain.roles import DepartmentRole
from motor_rag.audit.api import record_event
from motor_rag.shared.domain.errors import NotFoundError

DEPARTMENT = "department"


def _name_and_slug(name: str) -> tuple[str, str]:
    cleaned = clean_name(name)
    slug = slugify(cleaned)
    if not slug:
        raise InvalidDepartmentNameError
    return cleaned, slug


def _require_admin(actor: AccessScope) -> None:
    if not DocumentAccessPolicy.can_manage_departments(actor):
        raise NotFoundError


def _managed_department(
    actor: AccessScope, department_id: UUID, organization: Organization
) -> DepartmentInfo:
    department = organization.find_department(department_id)
    if department is None or not DocumentAccessPolicy.can_manage_members(actor, department_id):
        raise DepartmentNotFoundError
    return department


def create_department(
    actor: AccessScope, name: str, *, ip: str, organization: Organization
) -> DepartmentInfo:
    _require_admin(actor)
    cleaned, slug = _name_and_slug(name)
    if organization.name_taken(cleaned, slug):
        raise DepartmentExistsError
    department = organization.create_department(cleaned, slug)
    record_event(
        Actions.DEPARTMENT_CREATED,
        actor_id=actor.user_id,
        object_type=DEPARTMENT,
        object_id=str(department.id),
        ip=ip or None,
    )
    return department


def rename_department(
    actor: AccessScope, department_id: UUID, name: str, *, ip: str, organization: Organization
) -> None:
    _require_admin(actor)
    if organization.find_department(department_id) is None:
        raise DepartmentNotFoundError
    cleaned, slug = _name_and_slug(name)
    if organization.name_taken(cleaned, slug, except_id=department_id):
        raise DepartmentExistsError
    organization.rename_department(department_id, cleaned, slug)
    record_event(
        Actions.DEPARTMENT_RENAMED,
        actor_id=actor.user_id,
        object_type=DEPARTMENT,
        object_id=str(department_id),
        ip=ip or None,
    )


def set_department_rules(
    actor: AccessScope,
    department_id: UUID,
    rules: DepartmentRules,
    *,
    ip: str,
    organization: Organization,
) -> None:
    """Cuánto se guardan las conversaciones que lo citan y si su texto puede ir al modelo que
    escribe (ADR 0030). Solo quien administra la plataforma."""
    _require_admin(actor)
    found = organization.find_department(department_id)
    if found is None:
        raise DepartmentNotFoundError
    if found.rules == rules:
        return
    organization.set_rules(department_id, rules)
    record_event(
        Actions.DEPARTMENT_RULES_CHANGED,
        actor_id=actor.user_id,
        object_type=DEPARTMENT,
        object_id=str(department_id),
        metadata={
            "retention_days": rules.retention_days,
            "previous_retention_days": found.rules.retention_days,
            "writing_allowed": rules.writing_allowed,
        },
        ip=ip or None,
    )


def archive_department(
    actor: AccessScope, department_id: UUID, *, ip: str, now: datetime, organization: Organization
) -> None:
    """Sus miembros dejan de tener acceso por pertenecer a él. Las membresías se conservan."""
    _require_admin(actor)
    if organization.find_department(department_id) is None:
        raise DepartmentNotFoundError
    organization.archive_department(department_id, now)
    record_event(
        Actions.DEPARTMENT_ARCHIVED,
        actor_id=actor.user_id,
        object_type=DEPARTMENT,
        object_id=str(department_id),
        ip=ip or None,
    )


def set_member_role(
    actor: AccessScope,
    department_id: UUID,
    user_id: UUID,
    role: DepartmentRole,
    *,
    ip: str,
    organization: Organization,
) -> None:
    """Agrega a la persona al departamento o cambia su rol."""
    _managed_department(actor, department_id, organization)
    if not organization.is_active_person(user_id):
        raise NotFoundError
    previous = organization.role_of(user_id, department_id)
    if previous is role:
        return
    organization.set_role(user_id, department_id, role)
    metadata: dict[str, str] = {"user_id": str(user_id), "role": role.value}
    if previous is not None:
        metadata["previous_role"] = previous.value
    record_event(
        Actions.MEMBER_ADDED if previous is None else Actions.MEMBER_ROLE_CHANGED,
        actor_id=actor.user_id,
        object_type=DEPARTMENT,
        object_id=str(department_id),
        metadata=metadata,
        ip=ip or None,
    )


def remove_member(
    actor: AccessScope, department_id: UUID, user_id: UUID, *, ip: str, organization: Organization
) -> None:
    _managed_department(actor, department_id, organization)
    previous = organization.role_of(user_id, department_id)
    if previous is None or not organization.remove_member(user_id, department_id):
        raise NotFoundError
    record_event(
        Actions.MEMBER_REMOVED,
        actor_id=actor.user_id,
        object_type=DEPARTMENT,
        object_id=str(department_id),
        metadata={"user_id": str(user_id), "previous_role": previous.value},
        ip=ip or None,
    )


def visible_departments(actor: AccessScope, *, organization: Organization) -> list[DepartmentRow]:
    """El administrador ve todos; el responsable, los que administra; los demás, ninguno."""
    if DocumentAccessPolicy.can_manage_departments(actor):
        return organization.list_departments(only=None)
    managed = frozenset(
        department_id
        for department_id in actor.department_ids
        if DocumentAccessPolicy.can_manage_members(actor, department_id)
    )
    return organization.list_departments(only=managed) if managed else []


def department_members(
    actor: AccessScope, department_id: UUID, *, organization: Organization
) -> tuple[DepartmentInfo, list[MemberRow]]:
    department = _managed_department(actor, department_id, organization)
    return department, organization.list_members(department_id)


def add_member_by_email(
    actor: AccessScope,
    department_id: UUID,
    email: str,
    role: DepartmentRole,
    *,
    ip: str,
    organization: Organization,
) -> None:
    """Sin cuenta activa con ese correo, el error es el mismo que si no existiera."""
    _managed_department(actor, department_id, organization)
    user_id = organization.active_person_by_email(email)
    if user_id is None:
        raise PersonNotFoundError
    set_member_role(actor, department_id, user_id, role, ip=ip, organization=organization)
