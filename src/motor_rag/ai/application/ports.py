from typing import Protocol

from motor_rag.ai.domain.embeddings import EmbeddingModel


class EmbeddingProvider(Protocol):
    @property
    def model(self) -> EmbeddingModel: ...

    # Cuántos textos acepta en una sola llamada.
    @property
    def batch_size(self) -> int: ...

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Un vector por texto, en el mismo orden. Lanza `AIError` si no puede."""
