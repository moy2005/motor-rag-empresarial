"""Interfaz pública del módulo. Otros módulos solo importan desde aquí."""

import threading
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from django.utils import timezone

from motor_rag.access.api import acting_as, department_names, writing_blocked
from motor_rag.ai.api import (
    EmbeddingProvider,
    Purpose,
    call_ledger,
    chat_provider,
    embedding_provider,
    renews_at,
)
from motor_rag.chat.application.ask import (
    cited_chunks,
    draft_answer,
    exchanges,
    open_question,
    save_answer,
)
from motor_rag.chat.application.ports import StoredMessage
from motor_rag.chat.application.rehearse import Rehearsal, RehearsedQuote
from motor_rag.chat.application.rehearse import rehearse as _rehearse
from motor_rag.chat.application.understand import understand
from motor_rag.chat.application.write import Tools, Writer, request_writing
from motor_rag.chat.domain.conversation import (
    MAX_QUESTION,
    AlreadyWritingError,
    Answer,
    ConversationSummary,
    DailyAnswersSpentError,
    EmptyQuestionError,
    Exchange,
    Mode,
    Place,
    QuestionTooLongError,
    Quote,
    Status,
    clean_question,
)
from motor_rag.chat.domain.feedback import MAX_COMMENT, Reason, Vote, vote_of
from motor_rag.chat.domain.follow_up import HISTORY
from motor_rag.chat.domain.written import Block
from motor_rag.chat.infrastructure.repository import DjangoConversationStore
from motor_rag.chat.infrastructure.usage import (
    AnswersDay,
    QuestionsDay,
    VotesDay,
    answers_by_day,
    questions_by_day,
    vote_examples,
    votes_by_day,
)
from motor_rag.ingestion.api import PageImageUnavailableError, PageView, page_image, view_page
from motor_rag.retrieval.api import Degradation, Passage, SearchSettings, passages_by_id, search
from motor_rag.shared.domain.errors import NotFoundError

__all__ = [
    "MAX_COMMENT",
    "MAX_QUESTION",
    "AlreadyWritingError",
    "Answer",
    "AnswersDay",
    "Asked",
    "Block",
    "CitedPage",
    "ConversationSummary",
    "DailyAnswersSpentError",
    "EmptyQuestionError",
    "Exchange",
    "Mode",
    "Place",
    "QuestionTooLongError",
    "QuestionsDay",
    "Quote",
    "Reason",
    "Rehearsal",
    "RehearsedQuote",
    "Status",
    "Vote",
    "VotesDay",
    "Writer",
    "WritingQuota",
    "answers_by_day",
    "ask",
    "cited_page",
    "conversation",
    "questions_by_day",
    "rate",
    "recent_conversations",
    "rehearse",
    "request_written",
    "vote_examples",
    "votes_by_day",
    "write",
    "writer",
    "writing_quota",
    "written_exchange",
]

RECENT = 30
# Para escribir se buscan más pasajes que para copiar frases, y hasta cuatro del mismo
# documento: con ocho, 71 de las 75 preguntas reciben toda su evidencia (docs/evaluacion).
WRITING_PASSAGES = 8
WRITING_SETTINGS = SearchSettings(per_document=4)


@dataclass(frozen=True, slots=True)
class Asked:
    conversation_id: UUID
    exchange: Exchange
    degraded: Degradation | None  # faltó la IA: frases elegidas solo por palabras


def ask(
    user_id: UUID,
    raw_question: str,
    *,
    conversation_id: UUID | None = None,
    department_ids: frozenset[UUID] = frozenset(),
) -> Asked:
    """Responde con frases de los documentos que esa persona puede leer, sin LLM (ADR 0021).

    `department_ids` limita dónde se busca; nunca da permiso. Vacío: en todos (ADR 0025).
    """
    question = clean_question(raw_question)
    store = DjangoConversationStore()
    with acting_as(user_id):
        conversation_id, question_id = open_question(
            store, user_id, conversation_id, question, department_ids
        )
        previous = store.previous_questions(question_id, HISTORY)
    complete = understand(
        user_id, question, previous, provider=chat_provider(), ledger=call_ledger()
    )
    found = search(user_id, complete, department_ids=department_ids or None)
    draft = draft_answer(complete, found, _sentences(user_id))
    with acting_as(user_id):
        if complete != question:
            store.understand(question_id, complete)
        answer_id = save_answer(store, question_id, draft)
        pair = [m for m in store.messages(conversation_id) if m.id in {question_id, answer_id}]
    return Asked(conversation_id, _exchanges(user_id, pair)[0], draft.degraded)


def _exchanges(user_id: UUID, messages: list[StoredMessage]) -> list[Exchange]:
    cited = passages_by_id(user_id, cited_chunks(messages))
    places = {d for m in messages for d in m.department_ids}
    names = department_names(places) if places else {}
    return exchanges(messages, cited, timezone.now(), names)


def conversation(user_id: UUID, conversation_id: UUID) -> tuple[str, list[Exchange]]:
    """Título y preguntas con sus respuestas. Las fuentes se vuelven a comprobar al abrirla."""
    store = DjangoConversationStore()
    with acting_as(user_id):
        title = store.title(conversation_id)
        if title is None:
            raise NotFoundError
        messages = store.messages(conversation_id)
    return title, _exchanges(user_id, messages)


@dataclass(frozen=True, slots=True)
class WritingQuota:
    left: int  # respuestas escritas que le quedan hoy a esa persona
    renews_at: datetime


def writing_quota(user_id: UUID) -> WritingQuota:
    return WritingQuota(call_ledger().answers_left(user_id), renews_at(timezone.now()))


def _find(user_id: UUID, question: str, department_ids: frozenset[UUID]) -> tuple[Passage, ...]:
    return search(
        user_id,
        question,
        limit=WRITING_PASSAGES,
        department_ids=department_ids or None,
        settings=WRITING_SETTINGS,
    ).passages


def _sentences(user_id: UUID) -> EmbeddingProvider:
    return embedding_provider(Purpose.SENTENCES, user_id)


def _tools(user_id: UUID) -> Tools:
    return Tools(
        store=DjangoConversationStore(),
        ledger=call_ledger(),
        provider=chat_provider(),
        embedder=_sentences(user_id),
        find=_find,
        blocked=writing_blocked,
    )


def request_written(user_id: UUID, question_id: UUID) -> UUID:
    """Pide que el modelo escriba la respuesta (ADR 0023). La escribe quien llame a `writer`."""
    return request_writing(_tools(user_id), user_id, question_id, timezone.now())


def writer(user_id: UUID, message_id: UUID) -> Writer:
    return Writer(_tools(user_id), user_id, message_id)


def write(user_id: UUID, message_id: UUID) -> None:
    """Escribe la respuesta pedida, de principio a fin."""
    writing = writer(user_id, message_id)
    if writing.start(timezone.now()):
        writing.read(threading.Event())
        writing.finish()


def rehearse(user_id: UUID, question: str, *, added: Sequence[Passage] = ()) -> Rehearsal:
    """La respuesta escrita que recibiría esa persona, sin guardarla. Para la evaluación:
    gasta cuota como cualquier otra. `added`: pasajes de más, para probar ataques."""
    return _rehearse(_tools(user_id), user_id, clean_question(question), timezone.now(), added)


def written_exchange(user_id: UUID, message_id: UUID) -> tuple[UUID, Exchange]:
    """La conversación y la pregunta con sus respuestas. `message_id`: la pregunta o una
    respuesta suya."""
    store = DjangoConversationStore()
    with acting_as(user_id):
        found = store.located(message_id)
        if found is None:
            raise NotFoundError
        conversation_id, question_id = found
        messages = [m for m in store.messages(conversation_id) if question_id in {m.id, m.reply_to}]
    return conversation_id, _exchanges(user_id, messages)[0]


def rate(
    user_id: UUID,
    message_id: UUID,
    *,
    helpful: bool,
    reason: Reason | None = None,
    comment: str = "",
) -> tuple[UUID, Vote]:
    """«¿Te sirvió?» de una respuesta propia (ADR 0025). Se puede cambiar; cuenta la última.
    Devuelve la conversación y cómo quedó la opinión."""
    store = DjangoConversationStore()
    with acting_as(user_id):
        conversation_id = store.votable(message_id)
        if conversation_id is None:
            raise NotFoundError
        vote = store.vote(message_id, vote_of(helpful=helpful, reason=reason, comment=comment))
    return conversation_id, vote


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
