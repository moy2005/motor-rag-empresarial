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
from motor_rag.retrieval.api import passages_by_id, search
from motor_rag.shared.domain.errors import NotFoundError

__all__ = [
    "MAX_QUESTION",
    "Answer",
    "Asked",
    "ConversationSummary",
    "EmptyQuestionError",
    "Exchange",
    "QuestionTooLongError",
    "Quote",
    "Status",
    "ask",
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
