"""Preguntar y leer una conversación.

Guardar la pregunta y guardar la respuesta corren en transacciones distintas, dentro de
`acting_as`; entre ellas va la búsqueda, que abre la suya. Así la pregunta queda guardada
aunque la búsqueda falle.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID

from motor_rag.ai.api import AIError
from motor_rag.chat.application.ports import (
    ConversationStore,
    Embedder,
    NewCitation,
    StoredMessage,
)
from motor_rag.chat.domain.conversation import (
    Answer,
    Exchange,
    Mode,
    Quote,
    Role,
    Status,
    title_for,
)
from motor_rag.chat.domain.extractive import (
    PASSAGES,
    choose,
    context,
    embedding_text,
    rank,
    spans,
)
from motor_rag.retrieval.api import Passage, SearchResult
from motor_rag.shared.domain.errors import NotFoundError


def open_question(
    store: ConversationStore, user_id: UUID, conversation_id: UUID | None, question: str
) -> tuple[UUID, UUID]:
    """Guarda la pregunta, en una conversación nueva si no se indica.
    Devuelve la conversación y la pregunta."""
    if conversation_id is None:
        conversation_id = store.start(user_id, title_for(question))
    elif store.title(conversation_id) is None:
        raise NotFoundError
    return conversation_id, store.add_question(conversation_id, question)


@dataclass(frozen=True, slots=True)
class Draft:
    status: Status
    citations: tuple[NewCitation, ...]
    # Sin la IA, las frases se eligieron solo por palabras compartidas.
    degraded: bool = False


def section_of(passage: Passage) -> str:
    return passage.heading_path[-1] if passage.heading_path else passage.title


def draft_answer(question: str, found: SearchResult, embedder: Embedder) -> Draft:
    """Las frases que mejor responden, de los primeros pasajes de la búsqueda (ADR 0021)."""
    passages = found.passages[:PASSAGES]
    candidates = [span for index, p in enumerate(passages) for span in spans(p.content, index)]
    if not candidates:
        return Draft(Status.NO_EVIDENCE, (), degraded=found.degradation is not None)
    texts = [embedding_text(s, section_of(passages[s.passage])) for s in candidates]
    try:
        vectors = embedder.embed([question, *texts])
    except AIError:
        ranked = rank(question, None, candidates, None)
        degraded = True
    else:
        ranked = rank(question, vectors[0], candidates, vectors[1:])
        degraded = found.degradation is not None
    citations = tuple(
        NewCitation(
            marker=marker,
            chunk_id=passages[pick.span.passage].chunk_id,
            start=pick.span.start,
            end=pick.span.end,
            score=pick.score,
        )
        for marker, pick in enumerate(choose(ranked), start=1)
    )
    # La neurona de abstención decide si avisar que no hay respuesta clara (ADR 0020).
    status = Status.UNCLEAR if found.no_clear_answer else Status.ANSWERED
    return Draft(status, citations, degraded=degraded)


def save_answer(store: ConversationStore, conversation_id: UUID, draft: Draft) -> UUID:
    return store.add_answer(conversation_id, draft.status, Mode.EXTRACTIVE, draft.citations)


def _answer(message: StoredMessage, cited: Mapping[UUID, Passage]) -> Answer:
    status = message.status or Status.NO_EVIDENCE
    quotes = []
    for citation in message.citations:
        passage = cited.get(citation.chunk_id) if citation.chunk_id else None
        if passage is None:
            # Una fuente ya no se puede leer: se oculta toda la respuesta, no solo la cita.
            return Answer(message.id, status, message.created_at, (), revoked=True)
        before, text, after = context(passage.content, citation.start, citation.end)
        quotes.append(
            Quote(
                marker=citation.marker,
                chunk_id=passage.chunk_id,
                document_id=passage.document_id,
                title=passage.title,
                pages=passage.pages,
                section=section_of(passage) if passage.heading_path else "",
                before=before,
                text=text,
                after=after,
            )
        )
    return Answer(message.id, status, message.created_at, tuple(quotes))


def cited_chunks(messages: Sequence[StoredMessage]) -> list[UUID]:
    return [c.chunk_id for m in messages for c in m.citations if c.chunk_id is not None]


def exchanges(messages: Sequence[StoredMessage], cited: Mapping[UUID, Passage]) -> list[Exchange]:
    """Cada pregunta con la respuesta que la sigue, si ya la tiene."""
    result: list[Exchange] = []
    for index, message in enumerate(messages):
        if message.role is not Role.PERSON:
            continue
        following = messages[index + 1] if index + 1 < len(messages) else None
        answer = (
            _answer(following, cited)
            if following is not None and following.role is Role.ASSISTANT
            else None
        )
        result.append(Exchange(message.id, message.content, message.created_at, answer))
    return result
