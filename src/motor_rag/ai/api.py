"""Interfaz pública del módulo. Otros módulos solo importan desde aquí."""

from motor_rag.ai.application.ports import EmbeddingProvider
from motor_rag.ai.domain.embeddings import (
    DIMENSIONS,
    AIError,
    AINotConfiguredError,
    AIQuotaExceededError,
    AIResponseError,
    AIUnavailableError,
    EmbeddingModel,
)
from motor_rag.ai.infrastructure.cloudflare import BGE_M3
from motor_rag.ai.infrastructure.fake import FAKE, FakeEmbeddings, vector_for
from motor_rag.ai.infrastructure.wiring import embedding_provider

__all__ = [
    "BGE_M3",
    "DIMENSIONS",
    "FAKE",
    "AIError",
    "AINotConfiguredError",
    "AIQuotaExceededError",
    "AIResponseError",
    "AIUnavailableError",
    "EmbeddingModel",
    "EmbeddingProvider",
    "FakeEmbeddings",
    "embedding_provider",
    "vector_for",
]
