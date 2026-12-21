"""Interfaz pública del módulo. Otros módulos solo importan desde aquí."""

from motor_rag.ai.application.ports import (
    CallLedger,
    ChatProvider,
    ChatStream,
    EmbeddingProvider,
)
from motor_rag.ai.domain.chat import (
    FREE_NEURONS,
    ChatModel,
    ChatRequest,
    DailyLimitError,
    DailyLimits,
    FinishReason,
    Limit,
    Purpose,
    Spend,
    Usage,
    day_start,
    renews_at,
    worst_case,
)
from motor_rag.ai.domain.embeddings import (
    DIMENSIONS,
    AIError,
    AINotConfiguredError,
    AIQuotaExceededError,
    AIResponseError,
    AIUnavailableError,
    EmbeddingModel,
)
from motor_rag.ai.infrastructure.cloudflare import BGE_M3, GPT_OSS_20B
from motor_rag.ai.infrastructure.fake import FAKE, FAKE_CHAT, FakeChat, FakeEmbeddings, vector_for
from motor_rag.ai.infrastructure.spending import daily_spending
from motor_rag.ai.infrastructure.wiring import (
    call_ledger,
    chat_provider,
    daily_limits,
    embedding_provider,
)

__all__ = [
    "BGE_M3",
    "DIMENSIONS",
    "FAKE",
    "FAKE_CHAT",
    "FREE_NEURONS",
    "GPT_OSS_20B",
    "AIError",
    "AINotConfiguredError",
    "AIQuotaExceededError",
    "AIResponseError",
    "AIUnavailableError",
    "CallLedger",
    "ChatModel",
    "ChatProvider",
    "ChatRequest",
    "ChatStream",
    "DailyLimitError",
    "DailyLimits",
    "EmbeddingModel",
    "EmbeddingProvider",
    "FakeChat",
    "FakeEmbeddings",
    "FinishReason",
    "Limit",
    "Purpose",
    "Spend",
    "Usage",
    "call_ledger",
    "chat_provider",
    "daily_limits",
    "daily_spending",
    "day_start",
    "embedding_provider",
    "renews_at",
    "vector_for",
    "worst_case",
]
