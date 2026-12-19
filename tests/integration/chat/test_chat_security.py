"""Segunda barrera del chat: cada quien ve solo sus conversaciones y cita lo que puede leer."""

import pytest
from django.db import DatabaseError, connection, transaction

from motor_rag.access.api import acting_as
from motor_rag.access.models import Membership
from motor_rag.chat import api
from motor_rag.chat.models import Citation, Conversation, Message
from motor_rag.evaluation.application.load import LoadReport
from motor_rag.evaluation.infrastructure.files import Corpus
from motor_rag.ingestion.models import Chunk
from motor_rag.library.models import Document
from motor_rag.shared.domain.errors import NotFoundError
from tests.integration.chat.support import user_id

pytestmark = pytest.mark.django_db

VACATIONS = "¿Cuántos días de vacaciones me tocan al cumplir 3 años en la empresa?"


@pytest.fixture
def corpus(loaded_corpus: tuple[Corpus, LoadReport]) -> Corpus:
    return loaded_corpus[0]


def test_a_conversation_is_only_seen_by_its_author(corpus: Corpus) -> None:
    lucia, carmen = user_id("lucia"), user_id("carmen")
    asked = api.ask(lucia, VACATIONS)
    title, exchanges = api.conversation(lucia, asked.conversation_id)
    assert title == VACATIONS
    assert exchanges[0].answer is not None
    assert exchanges[0].answer.quotes
    with pytest.raises(NotFoundError):
        api.conversation(carmen, asked.conversation_id)
    with pytest.raises(NotFoundError):
        api.ask(carmen, "¿Y en el quinto año?", conversation_id=asked.conversation_id)
    assert api.recent_conversations(carmen) == []
    with acting_as(carmen):
        assert not Conversation.objects.filter(id=asked.conversation_id).exists()
        assert not Message.objects.filter(conversation_id=asked.conversation_id).exists()
        assert not Citation.objects.exists()
    # Sin nadie fijado, la base no muestra nada.
    assert not Conversation.objects.exists()


def test_a_citation_cannot_point_to_an_unreadable_chunk(corpus: Corpus) -> None:
    lucia = user_id("lucia")
    with acting_as(lucia):
        readable = set(Chunk.objects.values_list("id", flat=True))
    with acting_as(user_id("fernando")):
        hidden = Chunk.objects.exclude(id__in=readable)[0]
    with acting_as(lucia):
        conversation = Conversation.objects.create(user_id=lucia, title="Prueba")
        question = Message.objects.create(
            conversation=conversation, sequence=1, role="person", content="¿?"
        )
        answer = Message.objects.create(
            conversation=conversation,
            sequence=2,
            reply_to=question,
            role="assistant",
            status="answered",
            mode="extractive",
        )
        with pytest.raises(DatabaseError), transaction.atomic():
            Citation.objects.create(message=answer, marker=1, chunk=hidden, start=0, end=5, score=1)


def test_a_revoked_source_hides_the_answer(corpus: Corpus) -> None:
    carmen = user_id("carmen")
    asked = api.ask(carmen, "¿Cuál es el máximo de un gasto pagado con caja chica?")
    answer = asked.exchange.answer
    assert answer is not None
    assert answer.quotes
    assert not answer.revoked
    with acting_as(carmen):
        cited = Document.objects.filter(id__in=[q.document_id for q in answer.quotes])
        assert any(d.visibility != Document.VisibilityChoice.ORGANIZATION for d in cited)
    Membership.objects.filter(user_id=carmen).delete()
    _, exchanges = api.conversation(carmen, asked.conversation_id)
    assert exchanges[0].answer is not None
    assert exchanges[0].answer.revoked
    assert exchanges[0].answer.quotes == ()


def test_deleting_a_version_keeps_the_conversation() -> None:
    """La cita queda sin fragmento (`SET NULL`) y la respuesta se oculta, no se borra."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT confdeltype FROM pg_constraint WHERE conname = 'citation_chunk_id_fk'"
        )
        assert cursor.fetchone() == ("n",)
