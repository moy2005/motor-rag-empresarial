"""Retención de conversaciones (ADR 0030): se borran cuando pasa el plazo más corto de los
departamentos cuyos documentos citan. Las que no citan nada usan el plazo general."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime
from typing import Protocol
from uuid import UUID

# Cuántas conversaciones se borran por transacción: una purga grande no bloquea la tabla.
BATCH = 200


class RetentionStore(Protocol):
    def expired(self, now: datetime, general_days: int | None, limit: int) -> list[UUID]:
        """Conversaciones cuyo plazo ya pasó, contado desde su último mensaje."""
        ...

    def delete(self, conversation_ids: list[UUID]) -> None:
        """Borra cada conversación con sus mensajes, citas, votos y registros."""
        ...


def purge_expired(
    store: RetentionStore,
    now: datetime,
    general_days: int | None,
    *,
    worker: Callable[[], AbstractContextManager[None]],
) -> int:
    """Devuelve cuántas conversaciones borró."""
    total = 0
    while True:
        with worker():
            ids = store.expired(now, general_days, BATCH)
            if ids:
                store.delete(ids)
        total += len(ids)
        if len(ids) < BATCH:
            return total
