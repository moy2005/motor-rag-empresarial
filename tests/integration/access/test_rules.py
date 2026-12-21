"""Reglas del departamento: solo las cambia la administración y quedan en la bitácora
(ADR 0030)."""

import pytest
from django.test import Client

from motor_rag.access.api import writing_blocked
from motor_rag.access.models import Department, Membership
from motor_rag.audit.models import AuditEvent
from tests.integration.access.test_screens import logged, person

pytestmark = pytest.mark.django_db
RULES = "access.department_rules_changed"


@pytest.fixture
def legal() -> Department:
    return Department.objects.create(name="Legal", slug="legal")


@pytest.fixture
def admin() -> Client:
    person("jefa@empresa.mx", platform_role="admin")
    return logged("jefa@empresa.mx")


def rules_of(department: Department) -> tuple[int | None, bool]:
    department.refresh_from_db()
    return department.retention_days, department.writing_allowed


def test_new_departments_keep_everything_and_allow_writing(legal: Department) -> None:
    assert rules_of(legal) == (None, True)
    assert writing_blocked() == frozenset()


def test_admin_changes_the_rules(admin: Client, legal: Department) -> None:
    page = admin.get(f"/gestion/departamentos/{legal.id}/").content.decode()
    assert "Reglas del departamento" in page
    assert '<option value="sin-limite" selected>' in page
    response = admin.post(f"/gestion/departamentos/{legal.id}/reglas/", {"retention": "30"})
    assert response.status_code == 302
    assert rules_of(legal) == (30, False)
    assert writing_blocked() == frozenset({legal.id})
    event = AuditEvent.objects.get(action=RULES)
    assert event.object_id == str(legal.id)
    assert event.metadata == {
        "retention_days": 30,
        "previous_retention_days": None,
        "writing_allowed": False,
    }
    page = admin.get(f"/gestion/departamentos/{legal.id}/").content.decode()
    assert '<option value="30" selected>' in page


def test_saving_the_same_rules_records_nothing(admin: Client, legal: Department) -> None:
    same = {"retention": "sin-limite", "writing": "on"}
    admin.post(f"/gestion/departamentos/{legal.id}/reglas/", same)
    assert rules_of(legal) == (None, True)
    assert not AuditEvent.objects.filter(action=RULES).exists()


def test_only_listed_periods(admin: Client, legal: Department) -> None:
    response = admin.post(
        f"/gestion/departamentos/{legal.id}/reglas/", {"retention": "45"}, follow=True
    )
    assert "Elige uno de los plazos de la lista." in response.content.decode()
    assert rules_of(legal) == (None, True)


def test_managers_cannot_change_the_rules(legal: Department) -> None:
    manager = person("ana@empresa.mx")
    Membership.objects.create(user=manager, department=legal, role="manager")
    client = logged("ana@empresa.mx")
    assert (
        "Reglas del departamento"
        not in client.get(f"/gestion/departamentos/{legal.id}/").content.decode()
    )
    response = client.post(f"/gestion/departamentos/{legal.id}/reglas/", {"retention": "30"})
    assert response.status_code == 404
    assert rules_of(legal) == (None, True)
