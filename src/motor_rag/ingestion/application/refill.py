"""Vectores que faltan con un modelo: el que se prepara para reemplazar al activo, o el activo
si una versión se publicó justo durante el cambio (ADR 0032)."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Protocol
from uuid import UUID

from motor_rag.ai.api import EmbeddingModel, EmbeddingProvider
from motor_rag.ingestion.application.ports import PendingChunk

# Por corrida, para no gastar de golpe las neuronas del día: la siguiente sigue donde quedó.
BATCHES_PER_RUN = 20


class RefillStore(Protocol):
    def missing_in_force(self, model: EmbeddingModel, limit: int) -> list[PendingChunk]:
        """Fragmentos de versiones vigentes sin vector de ese modelo."""
        ...

    def known(self, hashes: set[str], model: EmbeddingModel) -> dict[str, list[float]]: ...

    def save(self, model: EmbeddingModel, vectors: list[tuple[UUID, list[float]]]) -> None: ...


def fill_missing(
    store: RefillStore,
    embedder: EmbeddingProvider,
    worker: Callable[[], AbstractContextManager[None]],
    *,
    batches: int = BATCHES_PER_RUN,
) -> int:
    """Cuántos fragmentos quedaron con vector. Un texto ya vectorizado se reutiliza sin gastar.
    Cada lote se guarda en su transacción: si la IA falla, lo hecho queda."""
    model = embedder.model
    filled = 0
    for _ in range(batches):
        with worker():
            pending = store.missing_in_force(model, embedder.batch_size)
            if not pending:
                break
            known = store.known({c.content_hash for c in pending}, model)
            reused = [(c.id, known[c.content_hash]) for c in pending if c.content_hash in known]
            if reused:
                store.save(model, reused)
        todo = [c for c in pending if c.content_hash not in known]
        if todo:
            computed = embedder.embed([c.content for c in todo])
            with worker():
                store.save(model, [(c.id, v) for c, v in zip(todo, computed, strict=True)])
        filled += len(pending)
    return filled
