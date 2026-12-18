"""La segunda barrera rápida (ADR 0019) da lo mismo que `DocumentAccessPolicy`.

Documentos reales en la base, una persona por combinación de membresía y estado, y todas las
visibilidades, accesos y archivados. Para cada persona se compara, documento por documento:

- la vista `library_readable_document` (la usan fragmentos y páginas) con `can_read`;
- lo que deja ver la política de `document` con `can_list` (leer o administrar);
- la función anterior, `library_document_readable`, con la vista.
"""

import itertools
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from django.db import connection
from django.utils import timezone

from motor_rag.access.api import (
    DocumentAccessPolicy,
    DocumentFacts,
    Visibility,
    acting_as,
    scope_for,
)
from motor_rag.access.models import Department, Membership
from motor_rag.identity.models import User
from motor_rag.library.models import Document, DocumentGrant

pytestmark = pytest.mark.django_db

MEMBERSHIPS = ["none", "reader", "editor", "manager", "other_department", "archived_department"]
GRANTS = ["none", "user", "expired_user", "own_department", "other_department", "someone_else"]


def make_person(membership: str, active: bool, world: dict[str, Department]) -> User:
    person = User.objects.create_user(
        f"{membership}-{active}-{uuid4().hex[:6]}@empresa.mx", "Persona", "x", is_active=active
    )
    department = {
        "reader": "legal",
        "editor": "legal",
        "manager": "legal",
        "other_department": "hr",
        "archived_department": "old",
    }.get(membership)
    if department:
        role = membership if membership in {"reader", "editor", "manager"} else "manager"
        Membership.objects.create(user=person, department=world[department], role=role)
    return person


def test_fast_rule_matches_the_policy_on_every_combination() -> None:
    world = {
        "legal": Department.objects.create(name="Legal", slug="legal"),
        "hr": Department.objects.create(name="RH", slug="rh"),
        "old": Department.objects.create(name="Viejo", slug="viejo"),
    }
    owner = make_person("manager", True, world)
    someone = make_person("none", True, world)
    people = [
        make_person(membership, active, world)
        for membership, active in itertools.product(MEMBERSHIPS, [True, False])
    ]
    past = timezone.now() - timedelta(days=1)
    facts: dict[UUID, DocumentFacts] = {}
    with acting_as(owner.id):
        for person, visibility, grant, archived in itertools.product(
            people, Visibility, GRANTS, [False, True]
        ):
            document = Document.objects.create(
                title=f"{visibility.value}-{grant}-{archived}",
                department=world["legal"],
                visibility=visibility.value,
                created_by=owner,
                archived_at=past if archived else None,
            )
            users: set[UUID] = set()
            departments: set[UUID] = set()
            if grant in {"user", "expired_user"}:
                expired = grant == "expired_user"
                DocumentGrant.objects.create(
                    document=document,
                    user=person,
                    granted_by=owner,
                    expires_at=past if expired else None,
                )
                if not expired:
                    users.add(person.id)
            elif grant == "someone_else":
                DocumentGrant.objects.create(document=document, user=someone, granted_by=owner)
                users.add(someone.id)
            elif grant in {"own_department", "other_department"}:
                keys = ["legal", "old"] if grant == "own_department" else ["hr"]
                for key in keys:
                    DocumentGrant.objects.create(
                        document=document, department=world[key], granted_by=owner
                    )
                    departments.add(world[key].id)
            facts[document.id] = DocumentFacts(
                department_id=world["legal"].id,
                visibility=visibility,
                archived=archived,
                grant_user_ids=frozenset(users),
                grant_department_ids=frozenset(departments),
            )
    # Se archiva el departamento después: su membresía ya no cuenta.
    Department.objects.filter(id=world["old"].id).update(archived_at=past)

    readable_total = 0
    for person in [*people, owner]:
        scope = scope_for(person.id)
        expected_read = {d for d, f in facts.items() if DocumentAccessPolicy.can_read(scope, f)}
        expected_list = {d for d, f in facts.items() if DocumentAccessPolicy.can_list(scope, f)}
        with acting_as(person.id), connection.cursor() as cursor:
            cursor.execute("SELECT id FROM library_readable_document")
            view = {row[0] for row in cursor.fetchall()}
            cursor.execute(
                "SELECT id FROM document WHERE library_document_readable("
                "id, department_id, visibility, archived_at IS NOT NULL)"
            )
            function = {row[0] for row in cursor.fetchall()}
            listed = set(Document.objects.values_list("id", flat=True))
        label = person.email
        assert view == expected_read, label
        assert function == view, label
        assert listed == expected_list, label
        readable_total += len(view)
    assert len(facts) == 12 * 3 * 6 * 2
    assert 0 < readable_total < len(facts) * 13
