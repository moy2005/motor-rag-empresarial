"""Cada llamada de vectores queda anotada con su gasto (ADR 0027)."""

from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

from motor_rag.ai.application.pause import Pause
from motor_rag.ai.application.ports import CallLedger, MeteredEmbeddingProvider
from motor_rag.ai.domain.chat import Purpose
from motor_rag.ai.domain.embeddings import AIUnavailableError, EmbeddingModel

# Tandas que se piden al mismo tiempo: las frases de una respuesta casi nunca pasan de tres.
AT_ONCE = 4


class MeteredEmbeddings:
    """Un `EmbeddingProvider` que anota en `ai_call` para qué y cuánto gastó cada llamada.

    Solo números: ni el texto ni los vectores se guardan. Acepta cualquier cantidad de textos:
    los parte en las tandas que admite el proveedor y las pide a la vez. Con `pause`, no llama
    mientras la IA no responde.
    """

    def __init__(
        self,
        provider: MeteredEmbeddingProvider,
        ledger: CallLedger,
        purpose: Purpose,
        user_id: UUID | None,
        pause: Pause | None = None,
    ) -> None:
        self._provider = provider
        self._ledger = ledger
        self._purpose = purpose
        self._user_id = user_id
        self._pause = pause

    @property
    def model(self) -> EmbeddingModel:
        return self._provider.model

    @property
    def batch_size(self) -> int:
        return self._provider.batch_size

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if self._pause:
            self._pause.check()
        size = self.batch_size
        batches = [texts[start : start + size] for start in range(0, len(texts), size)]
        with ThreadPoolExecutor(max_workers=min(AT_ONCE, len(batches))) as pool:
            calls = [pool.submit(self._provider.embed_metered, batch) for batch in batches]
        # Se anota aquí y no en cada hilo, que usaría otra conexión a la base. Lo que sí se
        # cobró queda anotado aunque otra tanda haya fallado.
        for call in calls:
            if call.exception() is None:
                self._ledger.record(self._user_id, self._purpose, self.model.name, call.result()[1])
        if self._pause:
            if any(isinstance(call.exception(), AIUnavailableError) for call in calls):
                self._pause.failed()
            else:
                self._pause.worked()
        return [vector for call in calls for vector in call.result()[0]]
