"""Conversaciones en PostgreSQL. RLS deja ver y escribir solo las propias (migración 0002)."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from django.db import ProgrammingError, transaction
from django.db.models import Max

from motor_rag.ai.api import EmbeddingProvider
from motor_rag.chat.application.ports import (
    NewCitation,
    NewRun,
    SearchTrace,
    SourceGoneError,
    StoredCitation,
    StoredMessage,
    WritingJob,
)
from motor_rag.chat.domain.conversation import (
    IN_PROGRESS,
    VOTABLE,
    ConversationSummary,
    Mode,
    Role,
    Status,
)
from motor_rag.chat.domain.feedback import Reason, Vote
from motor_rag.chat.infrastructure.models import (
    Citation,
    Conversation,
    Feedback,
    GenerationRun,
    Message,
    MessageDepartment,
    RetrievalRun,
)


def _vote(row: Feedback) -> Vote:
    return Vote(row.helpful, Reason(row.reason) if row.reason else None, row.comment)


class DjangoConversationStore:
    def start(self, user_id: UUID, title: str) -> UUID:
        return Conversation.objects.create(user_id=user_id, title=title).id

    def title(self, conversation_id: UUID) -> str | None:
        row = Conversation.objects.filter(id=conversation_id, archived_at__isnull=True)
        return row.values_list("title", flat=True).first()

    def _next(self, conversation_id: UUID) -> int:
        # Bloquea la conversación: dos pestañas no pueden tomar el mismo número.
        Conversation.objects.select_for_update().filter(id=conversation_id).exists()
        last = Message.objects.filter(conversation_id=conversation_id).aggregate(n=Max("sequence"))
        return (last["n"] or 0) + 1

    @transaction.atomic
    def add_question(
        self, conversation_id: UUID, text: str, department_ids: frozenset[UUID]
    ) -> UUID:
        question = Message.objects.create(
            conversation_id=conversation_id,
            sequence=self._next(conversation_id),
            role=Role.PERSON,
            content=text,
        )
        MessageDepartment.objects.bulk_create(
            MessageDepartment(message=question, department_id=d) for d in department_ids
        )
        return question.id

    def previous_questions(self, question_id: UUID, limit: int) -> list[str]:
        question = Message.objects.get(id=question_id)
        rows = Message.objects.filter(
            conversation_id=question.conversation_id,
            role=Role.PERSON,
            sequence__lt=question.sequence,
        ).order_by("-sequence")[:limit]
        return [m.search_text or m.content for m in reversed(rows)]

    def understand(self, question_id: UUID, search_text: str) -> None:
        Message.objects.filter(id=question_id, role=Role.PERSON).update(search_text=search_text)

    def _reply(self, question: Message, status: Status, mode: Mode) -> Message:
        return Message.objects.create(
            conversation_id=question.conversation_id,
            sequence=self._next(question.conversation_id),
            role=Role.ASSISTANT,
            status=status,
            mode=mode,
            reply_to=question,
        )

    @transaction.atomic
    def add_answer(
        self,
        question_id: UUID,
        status: Status,
        mode: Mode,
        citations: Sequence[NewCitation],
        trace: SearchTrace | None,
    ) -> UUID:
        message = self._reply(Message.objects.get(id=question_id), status, mode)
        self._cite(message.id, citations)
        if trace is not None:
            RetrievalRun.objects.create(
                message=message, embedding_model=trace.embedding_model, signals=trace.signals
            )
        return message.id

    def votable(self, message_id: UUID) -> UUID | None:
        return (
            Message.objects.filter(
                id=message_id, status__in=VOTABLE, conversation__archived_at__isnull=True
            )
            .values_list("conversation_id", flat=True)
            .first()
        )

    def vote(self, message_id: UUID, vote: Vote) -> Vote:
        values: dict[str, object] = {"helpful": vote.helpful}
        if vote.helpful or vote.explained:
            values.update(reason=vote.reason or "", comment=vote.comment)
        row, _ = Feedback.objects.update_or_create(message_id=message_id, defaults=values)
        return _vote(row)

    def _cite(self, message_id: UUID, citations: Sequence[NewCitation]) -> None:
        Citation.objects.bulk_create(
            Citation(
                message_id=message_id,
                marker=c.marker,
                chunk_id=c.chunk_id,
                start=c.start,
                end=c.end,
                score=c.score,
            )
            for c in citations
        )

    def writing_now(self, user_id: UUID, since: datetime) -> tuple[UUID, UUID] | None:
        row = (
            Message.objects.filter(
                conversation__user_id=user_id, status__in=IN_PROGRESS, created_at__gte=since
            )
            .values_list("id", "reply_to_id")
            .first()
        )
        return row if row and row[1] else None

    @transaction.atomic
    def request_written(self, question_id: UUID) -> UUID | None:
        question = Message.objects.filter(
            id=question_id, role=Role.PERSON, conversation__archived_at__isnull=True
        ).first()
        if question is None:
            return None
        return self._reply(question, Status.PENDING, Mode.WRITTEN).id

    @transaction.atomic
    def claim_written(self, message_id: UUID, since: datetime) -> WritingJob | None:
        # El cambio de estado es atómico: si llegan dos conexiones, solo una escribe.
        taken = Message.objects.filter(
            id=message_id, mode=Mode.WRITTEN, status=Status.PENDING, created_at__gte=since
        ).update(status=Status.WRITING)
        if not taken:
            return None
        message = Message.objects.select_related("reply_to").get(id=message_id)
        question = message.reply_to
        if question is None:  # la base no lo permite
            return None
        again = Message.objects.filter(
            reply_to=question, mode=Mode.WRITTEN, status=Status.ANSWERED
        ).exists()
        scope = MessageDepartment.objects.filter(message=question)
        return WritingJob(
            question.id,
            question.search_text or question.content,
            again,
            frozenset(scope.values_list("department_id", flat=True)),
        )

    def finish_written(
        self,
        message_id: UUID,
        status: Status,
        text: str,
        citations: Sequence[NewCitation],
        run: NewRun | None,
    ) -> None:
        try:
            with transaction.atomic():
                changed = Message.objects.filter(id=message_id, status=Status.WRITING).update(
                    status=status, content=text
                )
                if not changed:
                    return
                self._cite(message_id, citations)
                if run is not None:
                    GenerationRun.objects.create(
                        message_id=message_id,
                        call_id=run.call_id,
                        prompt=run.prompt,
                        finish_reason=run.finish_reason,
                        first_text_ms=run.first_text_ms,
                        duration_ms=run.duration_ms,
                    )
        except ProgrammingError as error:
            # RLS rechaza citar un fragmento que la persona ya no puede leer.
            raise SourceGoneError from error

    def located(self, message_id: UUID) -> tuple[UUID, UUID] | None:
        """La conversación y la pregunta de un mensaje, sea la pregunta o su respuesta."""
        row = Message.objects.filter(id=message_id, conversation__archived_at__isnull=True).first()
        return (row.conversation_id, row.reply_to_id or row.id) if row else None

    def recent(self, user_id: UUID, limit: int) -> list[ConversationSummary]:
        rows = Conversation.objects.filter(user_id=user_id, archived_at__isnull=True).order_by(
            "-created_at"
        )[:limit]
        return [ConversationSummary(c.id, c.title, c.created_at) for c in rows]

    def messages(self, conversation_id: UUID) -> list[StoredMessage]:
        rows = list(Message.objects.filter(conversation_id=conversation_id).order_by("sequence"))
        by_message: dict[UUID, list[StoredCitation]] = {m.id: [] for m in rows}
        for c in Citation.objects.filter(message_id__in=list(by_message)).order_by("marker"):
            by_message[c.message_id].append(StoredCitation(c.marker, c.chunk_id, c.start, c.end))
        places: dict[UUID, set[UUID]] = {m.id: set() for m in rows}
        for p in MessageDepartment.objects.filter(message_id__in=list(by_message)):
            places[p.message_id].add(p.department_id)
        votes = {
            f.message_id: _vote(f) for f in Feedback.objects.filter(message_id__in=list(by_message))
        }
        return [
            StoredMessage(
                id=m.id,
                role=Role(m.role),
                content=m.content,
                status=Status(m.status) if m.status else None,
                created_at=m.created_at,
                citations=tuple(by_message[m.id]),
                mode=Mode(m.mode) if m.mode else None,
                reply_to=m.reply_to_id,
                search_text=m.search_text,
                department_ids=frozenset(places[m.id]),
                vote=votes.get(m.id),
            )
            for m in rows
        ]

    def citation(self, message_id: UUID, marker: int) -> tuple[UUID, StoredCitation] | None:
        row = (
            Citation.objects.select_related("message")
            .filter(
                message_id=message_id,
                marker=marker,
                message__conversation__archived_at__isnull=True,
            )
            .first()
        )
        if row is None:
            return None
        found = StoredCitation(row.marker, row.chunk_id, row.start, row.end)
        return row.message.conversation_id, found


class BatchedEmbedder:
    """Parte los textos en tandas del tamaño que acepta el proveedor."""

    def __init__(self, provider: EmbeddingProvider) -> None:
        self._provider = provider

    def embed(self, texts: list[str]) -> list[list[float]]:
        size = self._provider.batch_size
        vectors: list[list[float]] = []
        for start in range(0, len(texts), size):
            vectors.extend(self._provider.embed(texts[start : start + size]))
        return vectors
