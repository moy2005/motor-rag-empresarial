from django.conf import settings

from motor_rag.ai.application.ports import EmbeddingProvider
from motor_rag.ai.infrastructure.cloudflare import CloudflareEmbeddings
from motor_rag.ai.infrastructure.fake import FakeEmbeddings


def embedding_provider() -> EmbeddingProvider:
    """`AI_PROVIDER`: «cloudflare» en desarrollo y en línea; «fake» en pruebas."""
    if settings.AI_PROVIDER == "fake":
        return FakeEmbeddings()
    return CloudflareEmbeddings(
        settings.CLOUDFLARE_ACCOUNT_ID, settings.CLOUDFLARE_API_TOKEN.get_secret_value()
    )
