"""Búsqueda híbrida autorizada: por significado, por palabras y por código, dentro del
alcance de la persona; se fusiona con RRF y se diversifica por documento (ADR 0018)."""

from dataclasses import dataclass
from uuid import UUID

from motor_rag.access.api import AccessScope, DocumentAccessPolicy
from motor_rag.ai.api import AIError, AIQuotaExceededError, EmbeddingProvider
from motor_rag.retrieval.application.ports import ChunkIndex
from motor_rag.retrieval.domain.fusion import Candidate, Source, diversify, fuse
from motor_rag.retrieval.domain.query import Query, code_pattern
from motor_rag.retrieval.domain.results import Degradation, SearchResult

MAX_LIMIT = 50


@dataclass(frozen=True, slots=True)
class SearchSettings:
    candidates: int = 50  # por cada lista antes de fusionar
    per_document: int = 2


def search(
    actor: AccessScope,
    raw: str,
    *,
    limit: int = 10,
    department_ids: frozenset[UUID] | None = None,
    index: ChunkIndex,
    embedder: EmbeddingProvider,
    settings: SearchSettings = SearchSettings(),
) -> SearchResult:
    """Debe correr dentro de `acting_as(actor.user_id)`: la base aplica RLS a cada consulta."""
    query = Query.parse(raw)
    limit = max(1, min(limit, MAX_LIMIT))
    read = DocumentAccessPolicy.read_filter(actor)
    if read.is_empty:
        return SearchResult(())
    lists: dict[Source, list[Candidate]] = {}
    degradation: Degradation | None = None
    try:
        [vector] = embedder.embed([query.text])
    except AIQuotaExceededError:
        degradation = Degradation.AI_QUOTA
    except AIError:
        degradation = Degradation.AI_UNAVAILABLE
    else:
        lists[Source.SEMANTIC] = index.semantic(
            read,
            embedder.model,
            vector,
            limit=settings.candidates,
            department_ids=department_ids,
        )
    lists[Source.LEXICAL] = index.lexical(
        read, query.text, limit=settings.candidates, department_ids=department_ids
    )
    if query.codes:
        lists[Source.CODE] = index.codes(
            read,
            [code_pattern(code) for code in query.codes],
            limit=settings.candidates,
            department_ids=department_ids,
        )
    chosen = diversify(fuse(lists), per_document=settings.per_document, limit=limit)
    return SearchResult(tuple(index.passages(read, chosen)), degradation)
