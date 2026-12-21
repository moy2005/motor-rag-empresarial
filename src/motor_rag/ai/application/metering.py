"""Cada llamada de vectores queda anotada con su gasto (ADR 0027)."""

from uuid import UUID

from motor_rag.ai.application.ports import CallLedger, MeteredEmbeddingProvider
from motor_rag.ai.domain.chat import Purpose
from motor_rag.ai.domain.embeddings import EmbeddingModel


class MeteredEmbeddings:
    """Un `EmbeddingProvider` que anota en `ai_call` para qué y cuánto gastó cada llamada.

    Solo números: ni el texto ni los vectores se guardan.
    """

    def __init__(
        self,
        provider: MeteredEmbeddingProvider,
        ledger: CallLedger,
        purpose: Purpose,
        user_id: UUID | None,
    ) -> None:
        self._provider = provider
        self._ledger = ledger
        self._purpose = purpose
        self._user_id = user_id

    @property
    def model(self) -> EmbeddingModel:
        return self._provider.model

    @property
    def batch_size(self) -> int:
        return self._provider.batch_size

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors, usage = self._provider.embed_metered(texts)
        self._ledger.record(self._user_id, self._purpose, self.model.name, usage)
        return vectors
