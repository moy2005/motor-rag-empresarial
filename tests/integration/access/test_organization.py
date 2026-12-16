from datetime import UTC, datetime

import pytest

from motor_rag.access.api import DepartmentRole, scope_for
from motor_rag.access.application import organization as cases
from motor_rag.access.domain.organization import DepartmentExistsError, DepartmentNotFoundError
from motor_rag.access.infrastructure.organization import DjangoOrganization
from motor_rag.access.models import Department, Membership
from motor_rag.audit.models import AuditEvent
from motor_rag.identity.models import User
from motor_rag.shared.domain.errors import NotFoundError

pytestmark = pytest.mark.django_db
org = DjangoOrganization()
NOW = datetime(2026, 12, 15, tzinfo=UTC)


@pytest.fixture
def admin() -> User:
    return User.objects.create_user("admin@empresa.mx", "Admin", "x", platform_role="admin")


@pytest.fixture
def ana() -> User:
    return User.objects.create_user("ana@empresa.mx", "Ana", "x")


@pytest.fixture
def legal() -> Department:
    return Department.objects.create(name="Legal", slug="legal")


def last_action() -> AuditEvent:
    event = AuditEvent.objects.order_by("-id").first()
    assert event
    return event


class TestDepartments:
    def test_admin_creates_a_department(self, admin: User) -> None:
        created = cases.create_department(
            scope_for(admin.id), " Recursos  Humanos ", ip="10.0.0.1", organization=org
        )
        assert (created.name, created.slug) == ("Recursos Humanos", "recursos-humanos")
        event = last_action()
        assert event.action == "access.department_created"
        assert (event.actor_id, event.object_id) == (admin.id, str(created.id))

    def test_names_are_unique_ignoring_case_and_accents(
        self, admin: User, legal: Department
    ) -> None:
        with pytest.raises(DepartmentExistsError):
            cases.create_department(scope_for(admin.id), "LEGAL", ip="", organization=org)
        Department.objects.create(name="Jurídico", slug="juridico")
        with pytest.raises(DepartmentExistsError):
            cases.create_department(scope_for(admin.id), "Juridico", ip="", organization=org)

    def test_only_admins_manage_departments(self, ana: User, legal: Department) -> None:
        Membership.objects.create(user=ana, department=legal, role="manager")
        with pytest.raises(NotFoundError):
            cases.create_department(scope_for(ana.id), "Compras", ip="", organization=org)
        with pytest.raises(NotFoundError):
            cases.archive_department(scope_for(ana.id), legal.id, ip="", now=NOW, organization=org)
        assert not AuditEvent.objects.exists()

    def test_rename_keeps_the_id(self, admin: User, legal: Department) -> None:
        cases.rename_department(
            scope_for(admin.id), legal.id, "Legal Corporativo", ip="", organization=org
        )
        legal.refresh_from_db()
        assert (legal.name, legal.slug) == ("Legal Corporativo", "legal-corporativo")
        assert last_action().action == "access.department_renamed"

    def test_archiving_removes_access_through_the_department(
        self, admin: User, ana: User, legal: Department
    ) -> None:
        Membership.objects.create(user=ana, department=legal, role="reader")
        cases.archive_department(scope_for(admin.id), legal.id, ip="", now=NOW, organization=org)
        assert scope_for(ana.id).department_ids == frozenset()
        assert Membership.objects.filter(user=ana).exists()
        with pytest.raises(DepartmentNotFoundError):
            cases.rename_department(scope_for(admin.id), legal.id, "Otro", ip="", organization=org)


class TestMembers:
    def test_admin_adds_and_changes_a_member(
        self, admin: User, ana: User, legal: Department
    ) -> None:
        actor = scope_for(admin.id)
        cases.set_member_role(
            actor, legal.id, ana.id, DepartmentRole.READER, ip="", organization=org
        )
        assert last_action().action == "access.member_added"
        cases.set_member_role(
            actor, legal.id, ana.id, DepartmentRole.EDITOR, ip="", organization=org
        )
        event = last_action()
        assert event.action == "access.member_role_changed"
        assert event.metadata == {
            "user_id": str(ana.id),
            "role": "editor",
            "previous_role": "reader",
        }
        assert scope_for(ana.id).role_in(legal.id) is DepartmentRole.EDITOR

    def test_same_role_records_nothing(self, admin: User, ana: User, legal: Department) -> None:
        Membership.objects.create(user=ana, department=legal, role="reader")
        cases.set_member_role(
            scope_for(admin.id), legal.id, ana.id, DepartmentRole.READER, ip="", organization=org
        )
        assert not AuditEvent.objects.exists()

    def test_manager_manages_only_their_department(self, ana: User, legal: Department) -> None:
        hr = Department.objects.create(name="RH", slug="rh")
        luis = User.objects.create_user("luis@empresa.mx", "Luis", "x")
        Membership.objects.create(user=ana, department=legal, role="manager")
        actor = scope_for(ana.id)
        cases.set_member_role(
            actor, legal.id, luis.id, DepartmentRole.READER, ip="", organization=org
        )
        with pytest.raises(DepartmentNotFoundError):
            cases.set_member_role(
                actor, hr.id, luis.id, DepartmentRole.READER, ip="", organization=org
            )

    @pytest.mark.parametrize("role", ["reader", "editor"])
    def test_readers_and_editors_cannot_manage_members(
        self, role: str, ana: User, legal: Department
    ) -> None:
        luis = User.objects.create_user("luis@empresa.mx", "Luis", "x")
        Membership.objects.create(user=ana, department=legal, role=role)
        with pytest.raises(DepartmentNotFoundError):
            cases.set_member_role(
                scope_for(ana.id), legal.id, luis.id, DepartmentRole.READER, ip="", organization=org
            )

    def test_inactive_people_cannot_be_added(
        self, admin: User, ana: User, legal: Department
    ) -> None:
        ana.is_active = False
        ana.save()
        with pytest.raises(NotFoundError):
            cases.set_member_role(
                scope_for(admin.id),
                legal.id,
                ana.id,
                DepartmentRole.READER,
                ip="",
                organization=org,
            )

    def test_remove_member(self, admin: User, ana: User, legal: Department) -> None:
        Membership.objects.create(user=ana, department=legal, role="editor")
        cases.remove_member(scope_for(admin.id), legal.id, ana.id, ip="", organization=org)
        assert scope_for(ana.id).department_ids == frozenset()
        event = last_action()
        assert event.action == "access.member_removed"
        assert event.metadata["previous_role"] == "editor"
        with pytest.raises(NotFoundError):
            cases.remove_member(scope_for(admin.id), legal.id, ana.id, ip="", organization=org)


def test_scope_reflects_the_database(ana: User, legal: Department) -> None:
    Membership.objects.create(user=ana, department=legal, role="manager")
    scope = scope_for(ana.id)
    assert scope.is_active
    assert not scope.is_platform_admin
    assert scope.role_in(legal.id) is DepartmentRole.MANAGER
    ana.is_active = False
    ana.save()
    assert scope_for(ana.id).department_ids == frozenset()


def test_department_with_members_cannot_be_deleted(ana: User, legal: Department) -> None:
    from django.db.models import ProtectedError

    Membership.objects.create(user=ana, department=legal, role="reader")
    with pytest.raises(ProtectedError):
        legal.delete()
