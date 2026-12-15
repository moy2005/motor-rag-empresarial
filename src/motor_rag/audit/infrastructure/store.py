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
