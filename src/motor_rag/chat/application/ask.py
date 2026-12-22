"""Preguntar y leer una conversación.

Guardar la pregunta y guardar la respuesta corren en transacciones distintas, dentro de
`acting_as`; entre ellas va la búsqueda, que abre la suya. Así la pregunta queda guardada
aunque la búsqueda falle.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from uuid import UUID

from motor_rag.ai.api import AIError, AIQuotaExceededError
from motor_rag.chat.application.ports import (
    ConversationStore,
    Embedder,
    NewCitation,
    SearchTrace,
    StoredMessage,
)
from motor_rag.chat.domain.conversation import (
    Answer,
    Exchange,
    Mode,
    Place,
    Quote,
    Role,
    Status,
    seen_status,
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
from motor_rag.chat.domain.written import blocks
from motor_rag.retrieval.api import Degradation, Passage, SearchResult
from motor_rag.shared.domain.errors import NotFoundError


def open_question(
    store: ConversationStore,
    user_id: UUID,
    conversation_id: UUID | None,
    question: str,
    department_ids: frozenset[UUID],
) -> tuple[UUID, UUID]:
    """Guarda la pregunta, en una conversación nueva si no se indica.
    Devuelve la conversación y la pregunta."""
    if conversation_id is None:
        conversation_id = store.start(user_id, title_for(question))
    elif store.title(conversation_id) is None:
        raise NotFoundError
    return conversation_id, store.add_question(conversation_id, question, department_ids)


@dataclass(frozen=True, slots=True)
class Draft:
    status: Status
    citations: tuple[NewCitation, ...]
    # Por qué faltó la IA: sin ella, las frases se eligieron solo por palabras compartidas.
    degraded: Degradation | None = None
    trace: SearchTrace | None = None


def section_of(passage: Passage) -> str:
    return passage.heading_path[-1] if passage.heading_path else passage.title


def draft_answer(question: str, found: SearchResult, embedder: Embedder) -> Draft:
    """Las frases que mejor responden, de los primeros pasajes de la búsqueda (ADR 0021)."""
    passages = found.passages[:PASSAGES]
    trace = SearchTrace(found.embedding_model, found.signals.as_dict()) if found.signals else None
    candidates = [span for index, p in enumerate(passages) for span in spans(p.content, index)]
    if not candidates:
        return Draft(Status.NO_EVIDENCE, (), degraded=found.degradation, trace=trace)
    texts = [embedding_text(s, section_of(passages[s.passage])) for s in candidates]
    degraded = found.degradation
    try:
        vectors = embedder.embed([question, *texts])
    except AIError as error:
        ranked = rank(question, None, candidates, None)
        spent = isinstance(error, AIQuotaExceededError)
        degraded = Degradation.AI_QUOTA if spent else Degradation.AI_UNAVAILABLE
    else:
        ranked = rank(question, vectors[0], candidates, vectors[1:])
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
    return Draft(status, citations, degraded=degraded, trace=trace)


def save_answer(store: ConversationStore, question_id: UUID, draft: Draft) -> UUID:
    return store.add_answer(
        question_id, draft.status, Mode.EXTRACTIVE, draft.citations, draft.trace
    )


def _answer(message: StoredMessage, cited: Mapping[UUID, Passage], now: datetime) -> Answer:
    status = seen_status(message.status or Status.NO_EVIDENCE, message.created_at, now)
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
    return Answer(
        message.id,
        status,
        message.created_at,
        tuple(quotes),
        blocks=blocks(message.content) if message.mode is Mode.WRITTEN else (),
        vote=message.vote,
    )


def cited_chunks(messages: Sequence[StoredMessage]) -> list[UUID]:
    return [c.chunk_id for m in messages for c in m.citations if c.chunk_id is not None]


def _shown(written: Sequence[Answer]) -> tuple[Answer | None, Status | None]:
    """De las versiones escritas, la que se muestra: la que está en curso, o la última buena.
    También cómo terminó el último intento, si no es esa."""
    if not written:
        return None, None
    last = written[-1]
    good = [a for a in written if a.status is Status.ANSWERED]
    if last.in_progress or not good:
        return last, None
    return good[-1], None if good[-1] is last else last.status


def exchanges(
    messages: Sequence[StoredMessage],
    cited: Mapping[UUID, Passage],
    now: datetime,
    departments: Mapping[UUID, str] = MappingProxyType({}),
) -> list[Exchange]:
    """Cada pregunta con sus respuestas, si ya las tiene. `departments`: sus nombres."""
    result: list[Exchange] = []
    for question in messages:
        if question.role is not Role.PERSON:
            continue
        replies = [m for m in messages if m.reply_to == question.id]
        copied = [m for m in replies if m.mode is not Mode.WRITTEN]
        written, last_try = _shown(
            [_answer(m, cited, now) for m in replies if m.mode is Mode.WRITTEN]
        )
        result.append(
            Exchange(
                question.id,
                question.content,
                question.created_at,
                _answer(copied[-1], cited, now) if copied else None,
                understood=question.search_text,
                written=written,
                last_try=last_try,
                places=tuple(
                    sorted(
                        (Place(d, departments.get(d, "")) for d in question.department_ids),
                        key=lambda place: place.name,
                    )
                ),
            )
        )
    return result
