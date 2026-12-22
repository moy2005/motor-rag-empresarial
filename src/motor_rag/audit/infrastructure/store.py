from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from uuid import UUID

from django.db import connection, transaction
from django.db.models import BigIntegerField, Count, Q, QuerySet, Sum
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast

from motor_rag.audit.domain.events import AuditEntry, AuditFilter, AuditRecord
from motor_rag.audit.infrastructure.models import AuditEvent


def save_entry(entry: AuditEntry) -> None:
    """Guarda en la conexión actual: si el cambio auditado se revierte, el evento también."""
    AuditEvent.objects.create(
        actor_id=entry.actor_id,
        action=entry.action,
        object_type=entry.object_type,
        object_id=entry.object_id,
        metadata=dict(entry.metadata),
        ip=entry.ip,
    )


@contextmanager
def one_at_a_time(key: str) -> Iterator[None]:
    """Candado de PostgreSQL que dura lo que la transacción: sirve entre varios procesos."""
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [key])
        yield


def count_entries(
    action: str, *, since: datetime, object_type: str = "", object_id: str = "", ip: str = ""
) -> int:
    events = AuditEvent.objects.filter(action=action, created_at__gte=since)
    if object_type:
        events = events.filter(object_type=object_type, object_id=object_id)
    if ip:
        events = events.filter(ip=ip)
    return events.count()


def sum_entries(
    actions: tuple[str, ...], *, actor_id: UUID, since: datetime, key: str
) -> tuple[int, int]:
    """Cuántos eventos y la suma de un número de su detalle."""
    events = AuditEvent.objects.filter(action__in=actions, actor_id=actor_id, created_at__gte=since)
    amount = Cast(KeyTextTransform(key, "metadata"), BigIntegerField())
    totals = events.aggregate(count=Count("id"), amount=Sum(amount))
    return totals["count"], totals["amount"] or 0


def _filtered(criteria: AuditFilter) -> "QuerySet[AuditEvent]":
    events = AuditEvent.objects.all()
    if criteria.action_prefix:
        events = events.filter(action__startswith=criteria.action_prefix)
    if criteria.person_id is not None:
        person = str(criteria.person_id)
        events = events.filter(
            Q(actor_id=criteria.person_id) | Q(object_id=person) | Q(metadata__user_id=person)
        )
    if criteria.since is not None:
        events = events.filter(created_at__gte=criteria.since)
    if criteria.until is not None:
        events = events.filter(created_at__lt=criteria.until)
    return events.order_by("-id")


def _record(event: AuditEvent) -> AuditRecord:
    return AuditRecord(
        id=event.id,
        created_at=event.created_at,
        actor_id=event.actor_id,
        action=event.action,
        object_type=event.object_type,
        object_id=event.object_id,
        metadata=event.metadata or {},
        ip=event.ip,
    )


def list_entries(criteria: AuditFilter, *, before_id: int | None, limit: int) -> list[AuditRecord]:
    events = _filtered(criteria)
    if before_id is not None:
        events = events.filter(id__lt=before_id)
    return [_record(event) for event in events[:limit]]


def iter_entries(criteria: AuditFilter, *, limit: int) -> Iterator[AuditRecord]:
    for event in _filtered(criteria)[:limit].iterator(chunk_size=500):
        yield _record(event)
