"""Interfaz pública del módulo. Otros módulos solo importan desde aquí."""

from collections.abc import Mapping
from datetime import datetime
from uuid import UUID

from motor_rag.audit.domain.events import AuditEntry, InvalidAuditEntryError, MetadataValue
from motor_rag.audit.infrastructure.store import count_entries, save_entry

__all__ = ["InvalidAuditEntryError", "count_events", "record_event"]


def record_event(
    action: str,
    *,
    actor_id: UUID | None = None,
    object_type: str = "",
    object_id: str = "",
    metadata: Mapping[str, MetadataValue] | None = None,
    ip: str | None = None,
) -> None:
    """Registra un evento en la bitácora.

    Se llama dentro de la misma transacción que el cambio, para que ambos se guarden o
    ninguno. `metadata` solo admite valores simples y rechaza claves con secretos o contenido.
    """
    save_entry(
        AuditEntry(
            action=action,
            actor_id=actor_id,
            object_type=object_type,
            object_id=object_id,
            metadata=metadata or {},
            ip=ip,
        )
    )


def count_events(
    action: str, *, since: datetime, object_type: str = "", object_id: str = "", ip: str = ""
) -> int:
    """Cuenta eventos recientes. Sirve, por ejemplo, para limitar intentos fallidos."""
    return count_entries(action, since=since, object_type=object_type, object_id=object_id, ip=ip)
