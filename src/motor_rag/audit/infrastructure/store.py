from datetime import datetime

from motor_rag.audit.domain.events import AuditEntry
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


def count_entries(
    action: str, *, since: datetime, object_type: str = "", object_id: str = "", ip: str = ""
) -> int:
    events = AuditEvent.objects.filter(action=action, created_at__gte=since)
    if object_type:
        events = events.filter(object_type=object_type, object_id=object_id)
    if ip:
        events = events.filter(ip=ip)
    return events.count()
