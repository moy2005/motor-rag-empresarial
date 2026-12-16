"""Quién ve un documento en la lista. Administrar no da lectura del contenido."""

from uuid import UUID, uuid4

import pytest

from motor_rag.access.domain.policy import AccessScope, DocumentAccessPolicy, DocumentFacts
from motor_rag.access.domain.roles import DepartmentRole, Visibility

LEGAL, HR = uuid4(), uuid4()
ANA = uuid4()
R, E, M = DepartmentRole.READER, DepartmentRole.EDITOR, DepartmentRole.MANAGER


def scope(roles: dict[UUID, DepartmentRole] | None = None, **extra: bool) -> AccessScope:
    return AccessScope(user_id=ANA, roles=roles or {}, **extra)


RESTRICTED = DocumentFacts(department_id=LEGAL, visibility=Visibility.RESTRICTED)


@pytest.mark.parametrize(
    ("person", "listed", "readable"),
    [
        (scope({LEGAL: R}), False, False),
        (scope({LEGAL: E}), True, False),
        (scope({LEGAL: M}), True, False),
        (scope({HR: M}), False, False),
        (scope({LEGAL: M}, is_active=False), False, False),
        (scope(is_platform_admin=True), False, False),
    ],
)
def test_editors_list_restricted_documents_without_reading_them(
    person: AccessScope, listed: bool, readable: bool
) -> None:
    assert DocumentAccessPolicy.can_list(person, RESTRICTED) is listed
    assert DocumentAccessPolicy.can_read(person, RESTRICTED) is readable


def test_listing_includes_everything_readable() -> None:
    granted = DocumentFacts(
        department_id=HR, visibility=Visibility.RESTRICTED, grant_user_ids=frozenset({ANA})
    )
    assert DocumentAccessPolicy.can_list(scope(), granted)
    assert DocumentAccessPolicy.can_list(scope(), DocumentFacts(HR, Visibility.ORGANIZATION))


@pytest.mark.parametrize(
    ("person", "expected"),
    [
        (scope({LEGAL: R}), False),
        (scope({LEGAL: E}), False),
        (scope({LEGAL: M}), True),
        (scope({HR: M}), False),
        (scope({LEGAL: M}, is_active=False), False),
        (scope(is_platform_admin=True), False),
    ],
)
def test_only_the_manager_handles_access_and_archiving(person: AccessScope, expected: bool) -> None:
    assert DocumentAccessPolicy.can_manage_access(person, LEGAL) is expected
