"""Segunda barrera: la base aplica la misma regla de lectura que `DocumentAccessPolicy`."""

import itertools
from uuid import UUID, uuid4

import pytest
from django.db import connection

from motor_rag.access.api import (
    DocumentAccessPolicy,
    DocumentFacts,
    Visibility,
    acting_as,
    scope_for,
)
from motor_rag.access.infrastructure.rls import current_user_id
from motor_rag.access.models import Department, Membership
from motor_rag.identity.models import User

pytestmark = pytest.mark.django_db

MEMBERSHIPS = ["none", "reader", "editor", "manager", "other_department", "archived_department"]
GRANTS = ["none", "user", "own_department", "other_department", "someone_else"]


def sql_can_read(user_id: UUID | None, facts: DocumentFacts) -> bool:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT access_can_read(%s, %s, %s, %s, %s::uuid[], %s::uuid[])",
            [
                user_id,
                facts.department_id,
                facts.visibility.value,
                facts.archived,
                list(facts.grant_user_ids),
                list(facts.grant_department_ids),
            ],
        )
        row = cursor.fetchone()
    assert row
    return bool(row[0])


@pytest.fixture
def world() -> dict[str, Department]:
    return {
        "legal": Department.objects.create(name="Legal", slug="legal"),
        "hr": Department.objects.create(name="RH", slug="rh"),
        "old": Department.objects.create(
            name="Viejo", slug="viejo", archived_at="2026-01-01T00:00Z"
        ),
    }


def make_person(membership: str, active: bool, world: dict[str, Department]) -> User:
    person = User.objects.create_user(
        f"{membership}-{active}-{uuid4().hex[:6]}@empresa.mx", "Persona", "x", is_active=active
    )
    if membership in {"reader", "editor", "manager"}:
        Membership.objects.create(user=person, department=world["legal"], role=membership)
    elif membership == "other_department":
        Membership.objects.create(user=person, department=world["hr"], role="manager")
    elif membership == "archived_department":
        Membership.objects.create(user=person, department=world["old"], role="manager")
    return person


def grants(kind: str, person: User, world: dict[str, Department]) -> dict[str, frozenset[UUID]]:
    users: frozenset[UUID] = frozenset()
    departments: frozenset[UUID] = frozenset()
    if kind == "user":
        users = frozenset({person.id})
    elif kind == "own_department":
        departments = frozenset({world["legal"].id, world["old"].id})
    elif kind == "other_department":
        departments = frozenset({world["hr"].id})
    elif kind == "someone_else":
        users = frozenset({uuid4()})
    return {"grant_user_ids": users, "grant_department_ids": departments}


def test_both_barriers_agree_on_every_combination(world: dict[str, Department]) -> None:
    people = {
        (membership, active): make_person(membership, active, world)
        for membership, active in itertools.product(MEMBERSHIPS, [True, False])
    }
    checked = readable = 0
    for (membership, active), visibility, grant, archived in itertools.product(
        itertools.product(MEMBERSHIPS, [True, False]), Visibility, GRANTS, [False, True]
    ):
        person = people[(membership, active)]
        facts = DocumentFacts(
            department_id=world["legal"].id,
            visibility=visibility,
            archived=archived,
            **grants(grant, person, world),
        )
        in_python = DocumentAccessPolicy.can_read(scope_for(person.id), facts)
        in_database = sql_can_read(person.id, facts)
        assert in_python == in_database, (membership, active, visibility, grant, archived)
        checked += 1
        readable += in_python
    assert checked == 12 * 3 * 5 * 2
    assert 0 < readable < checked


def test_without_a_person_nothing_is_readable(world: dict[str, Department]) -> None:
    facts = DocumentFacts(department_id=world["legal"].id, visibility=Visibility.ORGANIZATION)
    assert sql_can_read(None, facts) is False
    assert sql_can_read(uuid4(), facts) is False


@pytest.fixture
def probe(world: dict[str, Department]) -> str:
    """Tabla con RLS forzada, como las de contenido de la fase 4, incluso para su dueño."""
    with connection.cursor() as cursor:
        cursor.execute(
            """
            CREATE TEMP TABLE rls_probe (title text, department_id uuid, visibility text);
            ALTER TABLE rls_probe ENABLE ROW LEVEL SECURITY;
            ALTER TABLE rls_probe FORCE ROW LEVEL SECURITY;
            CREATE POLICY rls_probe_read ON rls_probe FOR SELECT
              USING (access_can_read(app_current_user(), department_id, visibility,
                                     false, '{}', '{}'));
            CREATE POLICY rls_probe_write ON rls_probe FOR INSERT WITH CHECK (true);
            """
        )
        cursor.executemany(
            "INSERT INTO rls_probe VALUES (%s, %s, %s)",
            [
                ("manual", world["legal"].id, "organization"),
                ("contrato", world["legal"].id, "department"),
                ("nómina", world["hr"].id, "department"),
                ("demanda", world["legal"].id, "restricted"),
            ],
        )
    return "rls_probe"


def visible_titles() -> set[str]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT title FROM rls_probe")
        return {row[0] for row in cursor.fetchall()}


def test_rls_shows_nothing_without_acting_as(probe: str) -> None:
    assert visible_titles() == set()


def test_rls_follows_the_person(probe: str, world: dict[str, Department]) -> None:
    lawyer = make_person("manager", True, world)
    outsider = make_person("other_department", True, world)
    with acting_as(lawyer.id):
        assert current_user_id() == lawyer.id
        assert visible_titles() == {"manual", "contrato"}
    with acting_as(outsider.id):
        assert visible_titles() == {"manual", "nómina"}
    assert current_user_id() is None
    assert visible_titles() == set()


def test_rls_follows_changes_inside_the_transaction(
    probe: str, world: dict[str, Department]
) -> None:
    person = make_person("reader", True, world)
    with acting_as(person.id):
        assert "contrato" in visible_titles()
        Membership.objects.filter(user=person).delete()
        assert visible_titles() == {"manual"}


def jit_setting() -> str:
    with connection.cursor() as cursor:
        cursor.execute("SHOW jit")
        row = cursor.fetchone()
    assert row
    return str(row[0])


def test_acting_as_turns_jit_off_and_back(world: dict[str, Department]) -> None:
    """Con RLS, compilar con JIT tomaba más que la consulta misma (ADR 0019)."""
    before = jit_setting()
    with acting_as(make_person("reader", True, world).id):
        assert jit_setting() == "off"
    assert jit_setting() == before
