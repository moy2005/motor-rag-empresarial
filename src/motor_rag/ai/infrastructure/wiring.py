from uuid import UUID

from django.conf import settings

from motor_rag.ai.application.metering import MeteredEmbeddings
from motor_rag.ai.application.ports import (
    CallLedger,
    ChatProvider,
    EmbeddingProvider,
    MeteredEmbeddingProvider,
)
from motor_rag.ai.domain.chat import DailyLimits, Purpose
from motor_rag.ai.infrastructure.cloudflare import CloudflareChat, CloudflareEmbeddings
from motor_rag.ai.infrastructure.fake import FakeChat, FakeEmbeddings
from motor_rag.ai.infrastructure.ledger import DjangoCallLedger


def embedding_provider(purpose: Purpose, user_id: UUID | None = None) -> EmbeddingProvider:
    """`AI_PROVIDER`: «cloudflare» en desarrollo y en línea; «fake» en pruebas.

    Cada llamada queda anotada con `purpose` y la persona, si la hay (ADR 0027).
    """
    provider: MeteredEmbeddingProvider
    if settings.AI_PROVIDER == "fake":
        provider = FakeEmbeddings()
    else:
        provider = CloudflareEmbeddings(
            settings.CLOUDFLARE_ACCOUNT_ID, settings.CLOUDFLARE_API_TOKEN.get_secret_value()
        )
    return MeteredEmbeddings(provider, call_ledger(), purpose, user_id)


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
