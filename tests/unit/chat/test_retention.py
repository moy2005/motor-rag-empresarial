"""Retención: borra por lotes hasta que no queda nada vencido (ADR 0030)."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from uuid import UUID, uuid4

from motor_rag.chat.application.retention import BATCH, purge_expired

NOW = datetime(2026, 12, 20, tzinfo=UTC)


class Store:
    def __init__(self, pending: int) -> None:
        self.pending = [uuid4() for _ in range(pending)]
        self.deleted: list[UUID] = []
        self.asked: list[tuple[datetime, int | None]] = []

    def expired(self, now: datetime, general_days: int | None, limit: int) -> list[UUID]:
        self.asked.append((now, general_days))
        return self.pending[:limit]

    def delete(self, conversation_ids: list[UUID]) -> None:
        self.deleted += conversation_ids
        self.pending = [c for c in self.pending if c not in conversation_ids]


transactions: list[int] = []


@contextmanager
def worker() -> Iterator[None]:
    transactions.append(1)
    yield


def test_deletes_in_batches_until_nothing_is_left() -> None:
    transactions.clear()
    store = Store(BATCH * 2 + 3)
    assert purge_expired(store, NOW, 90, worker=worker) == BATCH * 2 + 3
    assert store.pending == []
    assert len(transactions) == 3
    assert store.asked == [(NOW, 90)] * 3


def test_nothing_expired() -> None:
    transactions.clear()
    store = Store(0)
    assert purge_expired(store, NOW, None, worker=worker) == 0
    assert store.deleted == []
    assert len(transactions) == 1
