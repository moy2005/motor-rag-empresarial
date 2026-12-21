"""Interfaz pública del módulo. Otros módulos solo importan desde aquí."""

from collections.abc import Sequence
from uuid import UUID

from motor_rag.access.api import DocumentAccessPolicy, acting_as, scope_for
from motor_rag.ai.api import Purpose, embedding_provider
from motor_rag.ingestion.api import active_embedding_model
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
from motor_rag.retrieval.domain.training import (
    Example,
    TrainingError,
    Validation,
    choose_threshold,
    improves,
    measure,
    train,
)
from motor_rag.retrieval.infrastructure.abstention import EXAMPLES as ABSTENTION_EXAMPLES
from motor_rag.retrieval.infrastructure.abstention import WEIGHTS as ABSTENTION_WEIGHTS
from motor_rag.retrieval.infrastructure.abstention import (
    TrainingSummary,
    abstention_model,
    baseline_examples,
    finish_training,
    recent_trainings,
    start_training,
    trained_since,
    training_model,
)
from motor_rag.retrieval.infrastructure.feedback import redeem, ticket
from motor_rag.retrieval.infrastructure.memory import CacheVectorMemory
from motor_rag.retrieval.infrastructure.queries import PostgresChunkIndex
from motor_rag.retrieval.infrastructure.votes import (
    SearchVotesDay,
    search_vote_examples,
    search_votes_by_day,
)
from motor_rag.shared.domain.errors import DomainError

__all__ = [
    "ABSTENTION_EXAMPLES",
    "ABSTENTION_FEATURES",
    "ABSTENTION_WEIGHTS",
    "MAX_LENGTH",
    "MAX_LIMIT",
    "AbstentionModel",
    "AbstentionModelError",
    "Degradation",
    "EmptyQueryError",
    "Example",
    "Passage",
    "QueryTooLongError",
    "Ranked",
    "SearchResult",
    "SearchSettings",
    "SearchVotesDay",
    "Signals",
    "Source",
    "TrainingError",
    "TrainingSummary",
    "Validation",
    "VoteExpiredError",
    "abstention_model",
    "baseline_examples",
    "choose_threshold",
    "finish_training",
    "improves",
    "measure",
    "pages_label",
    "passages_by_id",
    "recent_trainings",
    "search",
    "search_embedding_model",
    "search_vote_examples",
    "search_votes_by_day",
    "sigmoid",
    "start_training",
    "train",
    "trained_since",
    "training_model",
    "vote",
    "vote_ticket",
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
            embedder=embedding_provider(Purpose.SEARCH, user_id, model=active_embedding_model()),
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


class VoteExpiredError(DomainError):
    code = "vote_expired"
    title = "Esta búsqueda ya venció. Búscalo otra vez para opinar."
    status = 409


def vote_ticket(user_id: UUID, result: SearchResult) -> str:
    """Lo que la pantalla devuelve si la persona vota. Vacío si no hay nada que valorar."""
    if result.signals is None or not result.passages:
        return ""
    return ticket(user_id, result.signals.as_dict(), result.embedding_model)


def vote(user_id: UUID, signed: str, *, helpful: bool) -> None:
    """«¿Te sirvió?» de una búsqueda (ADR 0025). Se puede cambiar; cuenta el último."""
    with acting_as(user_id):
        saved = redeem(user_id, signed, helpful=helpful)
    if not saved:
        raise VoteExpiredError


def search_embedding_model() -> str:
    """«proveedor/nombre» del modelo con que busca hoy la búsqueda por significado."""
    model = active_embedding_model()
    return f"{model.provider}/{model.name}"
