"""Interfaz pública del módulo. Otros módulos solo importan desde aquí."""

from dataclasses import dataclass
from uuid import UUID

from motor_rag.access.api import acting_as
from motor_rag.ai.api import embedding_provider
from motor_rag.chat.application.ask import (
    cited_chunks,
    draft_answer,
    exchanges,
    open_question,
    save_answer,
)
from motor_rag.chat.domain.conversation import (
    MAX_QUESTION,
    Answer,
    ConversationSummary,
    EmptyQuestionError,
    Exchange,
    QuestionTooLongError,
    Quote,
    Status,
    clean_question,
)
from motor_rag.chat.infrastructure.repository import BatchedEmbedder, DjangoConversationStore
from motor_rag.ingestion.api import PageImageUnavailableError, PageView, page_image, view_page
from motor_rag.retrieval.api import Passage, passages_by_id, search
from motor_rag.shared.domain.errors import NotFoundError

__all__ = [
    "MAX_QUESTION",
    "Answer",
    "Asked",
    "CitedPage",
    "ConversationSummary",
    "EmptyQuestionError",
    "Exchange",
    "QuestionTooLongError",
    "Quote",
    "Status",
    "ask",
    "cited_page",
    "conversation",
    "recent_conversations",
]

RECENT = 30


@dataclass(frozen=True, slots=True)
class Asked:
    conversation_id: UUID
    exchange: Exchange
    degraded: bool  # la IA no respondió: frases elegidas solo por palabras


def ask(
    user_id: UUID,
    raw_question: str,
    *,
    conversation_id: UUID | None = None,
    department_ids: frozenset[UUID] | None = None,
) -> Asked:
    """Responde con frases de los documentos que esa persona puede leer, sin LLM (ADR 0021)."""
    question = clean_question(raw_question)
    store = DjangoConversationStore()
    with acting_as(user_id):
        conversation_id, question_id = open_question(store, user_id, conversation_id, question)
    found = search(user_id, question, department_ids=department_ids)
    draft = draft_answer(question, found, BatchedEmbedder(embedding_provider()))
    with acting_as(user_id):
        answer_id = save_answer(store, conversation_id, draft)
        pair = [m for m in store.messages(conversation_id) if m.id in {question_id, answer_id}]
    cited = passages_by_id(user_id, cited_chunks(pair))
    return Asked(conversation_id, exchanges(pair, cited)[0], draft.degraded)


def conversation(user_id: UUID, conversation_id: UUID) -> tuple[str, list[Exchange]]:
    """Título y preguntas con sus respuestas. Las fuentes se vuelven a comprobar al abrirla."""
    store = DjangoConversationStore()
    with acting_as(user_id):
        title = store.title(conversation_id)
        if title is None:
            raise NotFoundError
        messages = store.messages(conversation_id)
    return title, exchanges(messages, passages_by_id(user_id, cited_chunks(messages)))


def recent_conversations(user_id: UUID) -> list[ConversationSummary]:
    with acting_as(user_id):
        return DjangoConversationStore().recent(user_id, RECENT)


@dataclass(frozen=True, slots=True)
class CitedPage:
    conversation_id: UUID
    passage: Passage
    page: PageView
    has_image: bool  # False: solo se puede ver como texto
    image_failed: bool  # tiene imagen, pero ahora no se pudo dibujar


def cited_page(
    user_id: UUID, message_id: UUID, marker: int, *, number: int | None = None, image: bool = True
) -> tuple[UUID, CitedPage | None]:
    """La conversación y la página de una cita propia, con la frase marcada (ADR 0022).

    Sin página si la fuente ya no se puede leer o cambió de versión. Con `image`, deja la
    imagen lista: si no se puede dibujar, quien la pidió muestra el texto.
    """
    with acting_as(user_id):
        found = DjangoConversationStore().citation(message_id, marker)
    if found is None:
        raise NotFoundError
    conversation_id, citation = found
    chunk_id = citation.chunk_id
    passage = passages_by_id(user_id, [chunk_id]).get(chunk_id) if chunk_id else None
    if passage is None:
        return conversation_id, None
    quote = passage.content[citation.start : citation.end]
    page = view_page(
        user_id, passage.version_id, chunk_id=passage.chunk_id, passage=quote, number=number
    )
    if page is None:
        raise NotFoundError
    failed = False
    if image and page.size is not None:
        try:
            failed = page_image(user_id, page.version_id, page.number) is None
        except PageImageUnavailableError:
            failed = True
    return conversation_id, CitedPage(conversation_id, passage, page, page.size is not None, failed)
