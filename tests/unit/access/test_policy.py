"""Matriz de lectura escrita a mano: cada fila es una regla de `docs/producto.md`."""

from uuid import UUID, uuid4

import pytest

from motor_rag.access.domain.policy import AccessScope, DocumentAccessPolicy, DocumentFacts
from motor_rag.access.domain.roles import DepartmentRole, Visibility

LEGAL, HR = uuid4(), uuid4()
ANA = uuid4()
R, E, M = DepartmentRole.READER, DepartmentRole.EDITOR, DepartmentRole.MANAGER
ORG, DEPT, RESTR = Visibility.ORGANIZATION, Visibility.DEPARTMENT, Visibility.RESTRICTED


def scope(roles: dict[UUID, DepartmentRole] | None = None, **extra: bool) -> AccessScope:
    return AccessScope(user_id=ANA, roles=roles or {}, **extra)


def doc(visibility: Visibility, **extra: object) -> DocumentFacts:
    return DocumentFacts(department_id=LEGAL, visibility=visibility, **extra)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("person", "document", "expected"),
    [
        # Organización: toda persona activa
        (scope(), doc(ORG), True),
        (scope({HR: R}), doc(ORG), True),
        (scope(is_active=False), doc(ORG), False),
        # Departamento: miembros del dueño, con cualquier rol
        (scope({LEGAL: R}), doc(DEPT), True),
        (scope({LEGAL: E}), doc(DEPT), True),
        (scope({LEGAL: M}), doc(DEPT), True),
        (scope({HR: M}), doc(DEPT), False),
        (scope(), doc(DEPT), False),
        # Departamento: más accesos explícitos
        (scope(), doc(DEPT, grant_user_ids=frozenset({ANA})), True),
        (scope({HR: R}), doc(DEPT, grant_department_ids=frozenset({HR})), True),
        (scope({HR: R}), doc(DEPT, grant_user_ids=frozenset({uuid4()})), False),
        # Restringida: solo accesos explícitos, ni siquiera el responsable
        (scope({LEGAL: M}), doc(RESTR), False),
        (scope({LEGAL: E}), doc(RESTR), False),
        (scope({LEGAL: R}), doc(RESTR, grant_user_ids=frozenset({ANA})), True),
        (scope({LEGAL: R}), doc(RESTR, grant_department_ids=frozenset({LEGAL})), True),
        (scope(), doc(RESTR, grant_department_ids=frozenset({LEGAL})), False),
        # El rol de plataforma no da acceso al contenido
        (scope(is_platform_admin=True), doc(DEPT), False),
        (scope(is_platform_admin=True), doc(RESTR), False),
        # Archivado: nadie, ni con acceso explícito
        (scope({LEGAL: M}), doc(ORG, archived=True), False),
        (scope(), doc(RESTR, archived=True, grant_user_ids=frozenset({ANA})), False),
        # Inactiva: nada, aunque tenga membresía o acceso
        (scope({LEGAL: M}, is_active=False), doc(DEPT), False),
        (scope(is_active=False), doc(RESTR, grant_user_ids=frozenset({ANA})), False),
    ],
)
def test_read_rules(person: AccessScope, document: DocumentFacts, expected: bool) -> None:
    assert DocumentAccessPolicy.can_read(person, document) is expected


@pytest.mark.parametrize(
    ("person", "edit", "members"),
    [
        (scope({LEGAL: R}), False, False),
        (scope({LEGAL: E}), True, False),
        (scope({LEGAL: M}), True, True),
        (scope({HR: M}), False, False),
        (scope(is_platform_admin=True), False, True),
        (scope({LEGAL: M}, is_active=False), False, False),
        (scope(is_platform_admin=True, is_active=False), False, False),
    ],
)
def test_management_rules(person: AccessScope, edit: bool, members: bool) -> None:
    assert DocumentAccessPolicy.can_edit_documents(person, LEGAL) is edit
    assert DocumentAccessPolicy.can_manage_members(person, LEGAL) is members


def test_only_active_admins_manage_departments() -> None:
    assert DocumentAccessPolicy.can_manage_departments(scope(is_platform_admin=True))
    assert not DocumentAccessPolicy.can_manage_departments(scope({LEGAL: M}))
    assert not DocumentAccessPolicy.can_manage_departments(
        scope(is_platform_admin=True, is_active=False)
    )


def test_inactive_scope_has_no_departments() -> None:
    inactive = scope({LEGAL: M}, is_active=False)
    assert inactive.department_ids == frozenset()
    assert DocumentAccessPolicy.read_filter(inactive).is_empty


def test_scope_roles_cannot_be_changed() -> None:
    roles = {LEGAL: R}
    person = scope(roles)
    roles[HR] = M
    assert person.role_in(HR) is None
    with pytest.raises(TypeError):
        person.roles[HR] = M  # type: ignore[index]


def test_roles_include_the_previous_ones() -> None:
    assert M.at_least(E)
    assert E.at_least(R)
    assert not R.at_least(E)
