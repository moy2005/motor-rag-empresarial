from uuid import UUID

from django.conf import settings

from motor_rag.ai.application.metering import MeteredEmbeddings
from motor_rag.ai.application.pause import Pause
from motor_rag.ai.application.ports import (
    CallLedger,
    ChatProvider,
    EmbeddingProvider,
    MeteredEmbeddingProvider,
)
from motor_rag.ai.domain.chat import DailyLimits, Purpose
from motor_rag.ai.domain.embeddings import EmbeddingModel
from motor_rag.ai.infrastructure.cloudflare import (
    BGE_M3,
    QWEN3_EMBEDDING,
    TIMEOUT_SECONDS,
    CloudflareChat,
    CloudflareEmbeddings,
)
from motor_rag.ai.infrastructure.fake import FAKE, FAKE_ALT, FakeChat, FakeEmbeddings
from motor_rag.ai.infrastructure.ledger import DjangoCallLedger

# Los modelos de vectores que se pueden usar con cada proveedor; el primero es el de siempre.
# Todos de 1024 dimensiones, como la columna `chunk_embedding.embedding` (ADR 0032).
EMBEDDING_CHOICES: dict[str, tuple[EmbeddingModel, ...]] = {
    "cloudflare": (BGE_M3, QWEN3_EMBEDDING),
    "fake": (FAKE, FAKE_ALT),
}

# Segundos que espera una persona antes de seguir sin la IA (ADR 0037). La ingesta corre en
# segundo plano: espera más y no hace pausas, porque Celery la reintenta.
PATIENCE = {Purpose.SEARCH: 4, Purpose.SENTENCES: 6}
_pause = Pause()


def embedding_choices() -> tuple[EmbeddingModel, ...]:
    """Los del proveedor configurado (`AI_PROVIDER`)."""
    return EMBEDDING_CHOICES[settings.AI_PROVIDER]


def embedding_provider(
    purpose: Purpose, user_id: UUID | None = None, model: EmbeddingModel | None = None
) -> EmbeddingProvider:
    """`AI_PROVIDER`: «cloudflare» en desarrollo y en línea; «fake» en pruebas.

    Cada llamada queda anotada con `purpose` y la persona, si la hay (ADR 0027). `model`: uno
    de `embedding_choices()`; sin él, el primero. La búsqueda y la ingesta piden el activo
    (ADR 0032).
    """
    chosen = model or embedding_choices()[0]
    if chosen not in embedding_choices():
        raise ValueError(f"modelo de vectores desconocido: {chosen.provider}/{chosen.name}")
    provider: MeteredEmbeddingProvider
    if settings.AI_PROVIDER == "fake":
        provider = FakeEmbeddings(chosen)
    else:
        provider = CloudflareEmbeddings(
            settings.CLOUDFLARE_ACCOUNT_ID,
            settings.CLOUDFLARE_API_TOKEN.get_secret_value(),
            chosen,
            PATIENCE.get(purpose, TIMEOUT_SECONDS),
        )
    pause = _pause if purpose in PATIENCE else None
    return MeteredEmbeddings(provider, call_ledger(), purpose, user_id, pause)


def chat_provider() -> ChatProvider:
    if settings.AI_PROVIDER == "fake":
        return FakeChat()
    return CloudflareChat(
        settings.CLOUDFLARE_ACCOUNT_ID, settings.CLOUDFLARE_API_TOKEN.get_secret_value()
    )


def daily_limits() -> DailyLimits:
    return DailyLimits(
        neurons=settings.AI_CHAT_DAILY_NEURONS,
        answers_per_person=settings.AI_CHAT_DAILY_ANSWERS,
    )


def call_ledger() -> CallLedger:
    return DjangoCallLedger(daily_limits())
