"""Búsqueda híbrida autorizada: por significado, por palabras y por código, dentro del
alcance de la persona; se fusiona con RRF y se diversifica por documento (ADR 0018)."""

import hashlib
from dataclasses import dataclass
from uuid import UUID

from motor_rag.access.api import AccessScope, DocumentAccessPolicy
from motor_rag.ai.api import AIError, AIQuotaExceededError, EmbeddingProvider
from motor_rag.retrieval.application.ports import ChunkIndex, VectorMemory
from motor_rag.retrieval.domain.abstention import AbstentionModel
from motor_rag.retrieval.domain.fusion import Candidate, Source, diversify, fuse
from motor_rag.retrieval.domain.query import Query, code_pattern
from motor_rag.retrieval.domain.results import Degradation, SearchResult
from motor_rag.retrieval.domain.signals import measure

MAX_LIMIT = 50


@dataclass(frozen=True, slots=True)
class SearchSettings:
    candidates: int = 50  # por cada lista antes de fusionar
    per_document: int = 2


def memory_key(user_id: UUID, embedder: EmbeddingProvider, query: Query) -> str:
    """Por persona: si fuera común, la velocidad delataría qué buscó otra persona (ADR 0019).
    Solo el hash: la memoria nunca guarda el texto de la pregunta."""
    model = embedder.model
    raw = f"{user_id}\x1f{model.provider}\x1f{model.name}\x1f{query.text.casefold()}"
    return hashlib.sha256(raw.encode()).hexdigest()


def _vector(
    actor: AccessScope, query: Query, embedder: EmbeddingProvider, memory: VectorMemory | None
) -> list[float]:
    key = memory_key(actor.user_id, embedder, query) if memory else ""
    if memory and (kept := memory.recall(key)) is not None:
        return kept
    [vector] = embedder.embed([query.text])
    if memory:
        memory.keep(key, vector)
    return vector


def search(
    actor: AccessScope,
    raw: str,
    *,
    limit: int = 10,
    department_ids: frozenset[UUID] | None = None,
    index: ChunkIndex,
    embedder: EmbeddingProvider,
    settings: SearchSettings = SearchSettings(),
    memory: VectorMemory | None = None,
    abstention: AbstentionModel | None = None,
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
        vector = _vector(actor, query, embedder, memory)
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
    fused = fuse(lists)
    chosen = diversify(fused, per_document=settings.per_document, limit=limit)
    passages = tuple(index.passages(read, chosen))
    signals = measure(query, lists, fused)
    model = f"{embedder.model.provider}/{embedder.model.name}"
    unclear = bool(passages) and abstention is not None and abstention.abstains(signals, model)
    return SearchResult(
        passages, degradation, signals, no_clear_answer=unclear, embedding_model=model
    )
