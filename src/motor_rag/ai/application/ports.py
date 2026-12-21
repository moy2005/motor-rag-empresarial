from typing import Protocol
from uuid import UUID

from motor_rag.ai.domain.chat import ChatModel, ChatRequest, FinishReason, Purpose, Usage
from motor_rag.ai.domain.embeddings import EmbeddingModel


class EmbeddingProvider(Protocol):
    @property
    def model(self) -> EmbeddingModel: ...

    # Cuántos textos acepta en una sola llamada.
    @property
    def batch_size(self) -> int: ...

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Un vector por texto, en el mismo orden. Lanza `AIError` si no puede."""


class MeteredEmbeddingProvider(Protocol):
    """Un proveedor que además dice cuánto costó cada llamada."""

    @property
    def model(self) -> EmbeddingModel: ...

    @property
    def batch_size(self) -> int: ...

    def embed_metered(self, texts: list[str]) -> tuple[list[list[float]], Usage]:
        """Los vectores y lo que cobró el proveedor. Lanza `AIError` si no puede."""
        ...


class ChatStream(Protocol):
    """Una respuesta que llega por pedazos. Cerrarla antes de tiempo la cancela."""

    @property
    def usage(self) -> Usage:
        """Lo gastado hasta ahora, también si se cortó."""
        ...

    @property
    def finish_reason(self) -> FinishReason | None:
        """None mientras no termine."""
        ...

    def __iter__(self) -> "ChatStream": ...

    def __next__(self) -> str:
        """El siguiente pedazo de texto; vacío mientras el modelo razona. Lanza `AIError`."""
        ...

    def close(self) -> None: ...


class ChatProvider(Protocol):
    @property
    def model(self) -> ChatModel: ...

    def stream(self, request: ChatRequest) -> ChatStream:
        """Lanza `AIError` si no puede empezar."""
        ...


class CallLedger(Protocol):
    """Una fila por llamada al modelo de chat. La cuenta del día sale de ahí."""

    def reserve(self, user_id: UUID, purpose: Purpose, model: ChatModel, neurons: float) -> UUID:
        """Aparta lo que la llamada podría gastar. Lanza `DailyLimitError` si no cabe."""
        ...

    def settle(self, call_id: UUID, usage: Usage) -> None:
        """Cambia lo apartado por lo gastado de verdad."""
        ...

    def answers_left(self, user_id: UUID) -> int:
        """Cuántas respuestas escritas le quedan hoy a esa persona. Cero si se acabó para todos."""
        ...

    def record(self, user_id: UUID | None, purpose: Purpose, model: str, usage: Usage) -> None:
        """Anota una llamada que ya terminó, sin apartar nada antes: los vectores (ADR 0027)."""
        ...
