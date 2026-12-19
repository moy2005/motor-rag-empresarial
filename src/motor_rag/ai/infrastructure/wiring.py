from django.conf import settings

from motor_rag.ai.application.ports import CallLedger, ChatProvider, EmbeddingProvider
from motor_rag.ai.domain.chat import DailyLimits
from motor_rag.ai.infrastructure.cloudflare import CloudflareChat, CloudflareEmbeddings
from motor_rag.ai.infrastructure.fake import FakeChat, FakeEmbeddings
from motor_rag.ai.infrastructure.ledger import DjangoCallLedger


def embedding_provider() -> EmbeddingProvider:
    """`AI_PROVIDER`: «cloudflare» en desarrollo y en línea; «fake» en pruebas."""
    if settings.AI_PROVIDER == "fake":
        return FakeEmbeddings()
    return CloudflareEmbeddings(
        settings.CLOUDFLARE_ACCOUNT_ID, settings.CLOUDFLARE_API_TOKEN.get_secret_value()
    )


def chat_provider() -> ChatProvider:
    if settings.AI_PROVIDER == "fake":
        return FakeChat()
    return CloudflareChat(
        settings.CLOUDFLARE_ACCOUNT_ID, settings.CLOUDFLARE_API_TOKEN.get_secret_value()
    )


def call_ledger() -> CallLedger:
    return DjangoCallLedger(
        DailyLimits(
            neurons=settings.AI_CHAT_DAILY_NEURONS,
            answers_per_person=settings.AI_CHAT_DAILY_ANSWERS,
        )
    )
