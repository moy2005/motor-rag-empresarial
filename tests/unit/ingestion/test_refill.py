"""Rellenar vectores que faltan con otro modelo (ADR 0032)."""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID, uuid4

import pytest

from motor_rag.ai.api import FAKE_ALT, EmbeddingModel, FakeEmbeddings
from motor_rag.ingestion.application.ports import PendingChunk
from motor_rag.ingestion.application.refill import fill_missing
from motor_rag.ingestion.infrastructure.embedding_models import Coverage


class Store:
    def __init__(self, texts: list[str]) -> None:
        self.chunks = [PendingChunk(uuid4(), t, f"h-{t}") for t in texts]
        self.saved: dict[UUID, list[float]] = {}

    def missing_in_force(self, model: EmbeddingModel, limit: int) -> list[PendingChunk]:
        return [c for c in self.chunks if c.id not in self.saved][:limit]

    def known(self, hashes: set[str], model: EmbeddingModel) -> dict[str, list[float]]:
        by_id = {c.id: c.content_hash for c in self.chunks}
        return {by_id[i]: v for i, v in self.saved.items() if by_id[i] in hashes}

    def save(self, model: EmbeddingModel, vectors: list[tuple[UUID, list[float]]]) -> None:
        for chunk_id, vector in vectors:
            self.saved.setdefault(chunk_id, vector)


@contextmanager
def worker() -> Iterator[None]:
    yield


def test_fills_in_batches_and_stops_when_nothing_is_missing() -> None:
    store = Store([f"texto {i}" for i in range(70)])
    embedder = FakeEmbeddings(FAKE_ALT)
    assert fill_missing(store, embedder, worker) == 70
    assert [len(call) for call in embedder.calls] == [32, 32, 6]
    assert fill_missing(store, embedder, worker) == 0


def test_identical_texts_do_not_spend_twice() -> None:
    store = Store(["igual", "otro"])
    store.chunks.append(PendingChunk(uuid4(), "igual", "h-igual"))
    embedder = FakeEmbeddings(FAKE_ALT)
    store.save(FAKE_ALT, [(store.chunks[0].id, [1.0])])
    assert fill_missing(store, embedder, worker) == 2
    assert embedder.calls == [["otro"]]
    assert store.saved[store.chunks[2].id] == [1.0]


def test_each_run_has_a_ceiling() -> None:
    store = Store([f"texto {i}" for i in range(100)])
    assert fill_missing(store, FakeEmbeddings(FAKE_ALT), worker, batches=2) == 64


@pytest.mark.parametrize(
    ("done", "total", "percent", "complete"),
    [(0, 0, 100, True), (199, 200, 99, False), (200, 200, 100, True), (1, 3, 33, False)],
)
def test_coverage_never_says_100_if_one_is_missing(
    done: int, total: int, percent: int, complete: bool
) -> None:
    coverage = Coverage(done, total)
    assert (coverage.percent, coverage.complete) == (percent, complete)
