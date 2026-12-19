"""Interfaz pública del módulo. Otros módulos solo importan desde aquí."""

from collections.abc import Sequence
from uuid import UUID

from motor_rag.access.api import DocumentAccessPolicy, acting_as, scope_for
from motor_rag.ai.api import embedding_provider
from motor_rag.retrieval.application.search import MAX_LIMIT, SearchSettings
from motor_rag.retrieval.application.search import search as _search
from motor_rag.retrieval.domain.abstention import FEATURES as ABSTENTION_FEATURES
from motor_rag.retrieval.domain.abstention import (
    AbstentionModel,
    AbstentionModelError,
    sigmoid,
)
from motor_rag.retrieval.domain.excerpt import pages_label
from motor_rag.retrieval.domain.fusion import Ranked, Source
from motor_rag.retrieval.domain.query import MAX_LENGTH, EmptyQueryError, QueryTooLongError
from motor_rag.retrieval.domain.results import Degradation, Passage, SearchResult
from motor_rag.retrieval.domain.signals import Signals
from motor_rag.retrieval.infrastructure.abstention import WEIGHTS as ABSTENTION_WEIGHTS
from motor_rag.retrieval.infrastructure.abstention import abstention_model
from motor_rag.retrieval.infrastructure.memory import CacheVectorMemory
from motor_rag.retrieval.infrastructure.queries import PostgresChunkIndex

__all__ = [
    "ABSTENTION_FEATURES",
    "ABSTENTION_WEIGHTS",
    "MAX_LENGTH",
    "MAX_LIMIT",
    "AbstentionModel",
    "AbstentionModelError",
    "Degradation",
    "EmptyQueryError",
    "Passage",
    "QueryTooLongError",
    "Ranked",
    "SearchResult",
    "SearchSettings",
    "Signals",
    "Source",
    "pages_label",
    "passages_by_id",
    "search",
    "sigmoid",
]


def search(
    user_id: UUID,
    text: str,
    *,
    limit: int = 10,
    department_ids: frozenset[UUID] | None = None,
    settings: SearchSettings | None = None,
) -> SearchResult:
    """Busca en lo que esa persona puede leer, con su alcance vigente. Sin LLM."""
    with acting_as(user_id):
        return _search(
            scope_for(user_id),
            text,
            limit=limit,
            department_ids=department_ids,
            index=PostgresChunkIndex(),
            embedder=embedding_provider(),
            settings=settings or SearchSettings(),
            memory=CacheVectorMemory(),
            abstention=abstention_model(),
        )


def passages_by_id(user_id: UUID, chunk_ids: Sequence[UUID]) -> dict[UUID, Passage]:
    """Los fragmentos citados que esa persona todavía puede leer, en su versión vigente.
    Faltan los que ya no: un permiso revocado, un documento archivado o una versión nueva."""
    with acting_as(user_id):
        read = DocumentAccessPolicy.read_filter(scope_for(user_id))
        return PostgresChunkIndex().by_id(read, chunk_ids)
