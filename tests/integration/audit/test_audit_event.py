from uuid import uuid4

import pytest
from django.db import DatabaseError, IntegrityError, transaction

from motor_rag.audit.api import InvalidAuditEntryError, record_event
from motor_rag.audit.models import AuditEvent

pytestmark = pytest.mark.django_db


def test_record_event_saves_a_row() -> None:
    actor = uuid4()
    record_event(
        "access.member_added",
        actor_id=actor,
        object_type="department",
        object_id="rh",
        metadata={"role": "editor"},
        ip="198.51.100.4",
    )
    event = AuditEvent.objects.get()
    assert (event.actor_id, event.action, event.object_id) == (actor, "access.member_added", "rh")
    assert event.metadata == {"role": "editor"}
    assert event.ip == "198.51.100.4"


def test_invalid_entry_is_not_saved() -> None:
    with pytest.raises(InvalidAuditEntryError):
        record_event("borrar todo")
    assert not AuditEvent.objects.exists()


def _create_department_and_fail() -> None:
    with transaction.atomic():
        record_event("access.department_created", object_type="department", object_id="legal")
        raise RuntimeError


def test_event_is_rolled_back_with_the_change() -> None:
    with pytest.raises(RuntimeError):
        _create_department_and_fail()
    assert not AuditEvent.objects.exists()


def test_database_rejects_invalid_action() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        AuditEvent.objects.create(action="sin formato")


def test_events_cannot_be_edited() -> None:
    record_event("identity.logout")
    with pytest.raises(DatabaseError, match="solo admite inserciones"), transaction.atomic():
        AuditEvent.objects.update(action="identity.login_succeeded")


def test_events_cannot_be_deleted() -> None:
    record_event("identity.logout")
    with pytest.raises(DatabaseError, match="solo admite inserciones"), transaction.atomic():
        AuditEvent.objects.all().delete()
    assert AuditEvent.objects.count() == 1
