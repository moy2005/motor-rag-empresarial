"""Interfaz pública del módulo. Otros módulos solo importan desde aquí."""

from collections.abc import Iterator, Mapping
from contextlib import AbstractContextManager
from datetime import datetime
from uuid import UUID

from motor_rag.audit.domain.events import (
    AuditEntry,
    AuditFilter,
    AuditRecord,
    InvalidAuditEntryError,
    MetadataValue,
)
from motor_rag.audit.infrastructure.store import (
    count_entries,
    iter_entries,
    list_entries,
    one_at_a_time,
    save_entry,
    sum_entries,
)

__all__ = [
    "AuditFilter",
    "AuditRecord",
    "InvalidAuditEntryError",
    "MetadataValue",
    "count_events",
    "export_events",
    "list_events",
    "record_event",
    "sum_events",
    "take_turns",
]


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


def take_turns(key: str) -> AbstractContextManager[None]:
    """Contar y registrar sin que otra petición con la misma clave se cuele en medio. Abre una
    transacción: un error lanzado adentro deshace lo registrado."""
    return one_at_a_time(key)


def sum_events(
    actions: tuple[str, ...], *, actor_id: UUID, since: datetime, key: str
) -> tuple[int, int]:
    """Cuántos eventos hizo una persona desde `since` y la suma del número `key` de su
    detalle. Sirve, por ejemplo, para el límite de subida por persona."""
    return sum_entries(actions, actor_id=actor_id, since=since, key=key)


def list_events(
    criteria: AuditFilter, *, before_id: int | None = None, limit: int = 50
) -> list[AuditRecord]:
    """Más recientes primero. Para la página siguiente, `before_id` es el último id recibido."""
    return list_entries(criteria, before_id=before_id, limit=limit)


def export_events(criteria: AuditFilter, *, limit: int) -> Iterator[AuditRecord]:
    """Recorre hasta `limit` eventos sin cargarlos todos en memoria."""
    return iter_entries(criteria, limit=limit)
