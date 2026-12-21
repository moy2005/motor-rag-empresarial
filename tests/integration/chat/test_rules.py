"""Reglas del departamento en el chat (ADR 0030): qué texto recibe el modelo que escribe y
cuándo se borran las conversaciones."""

from datetime import timedelta
from uuid import UUID

import pytest
from django.utils import timezone
from pytest_django.fixtures import Settings

from motor_rag.access.api import acting_as, ensure_department
from motor_rag.access.models import Department
from motor_rag.ai.api import FakeChat
from motor_rag.ai.infrastructure.fake import copy_first_passage
from motor_rag.chat import api
from motor_rag.chat.api import Status
from motor_rag.chat.application.retention import purge_expired
from motor_rag.chat.infrastructure.retention import DjangoRetention
from motor_rag.chat.interface import tasks
from motor_rag.chat.models import Citation, Conversation, Feedback, Message, RetrievalRun
from motor_rag.evaluation.application.load import LoadReport
from motor_rag.evaluation.infrastructure.files import Corpus
from motor_rag.shared.infrastructure.worker_role import as_worker
from tests.integration.chat.support import user_id

pytestmark = pytest.mark.django_db

QUESTION = "¿Cuál es el máximo de un gasto pagado con caja chica?"
OTHER = "¿Cuántos días de vacaciones tengo en el primer año?"
NOWHERE = "¿Cuántos tornillos lleva el satélite de la empresa?"


@pytest.fixture
def corpus(loaded_corpus: tuple[Corpus, LoadReport]) -> Corpus:
    return loaded_corpus[0]


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> FakeChat:
    fake = FakeChat(copy_first_passage)
    monkeypatch.setattr(api, "chat_provider", lambda: fake)
    return fake


def cited_departments(who: UUID, conversation_id: UUID) -> set[UUID]:
    with acting_as(who):
        rows = Citation.objects.filter(message__conversation_id=conversation_id)
        return set(rows.values_list("chunk__version__document__department_id", flat=True))


def purge(after: timedelta, general_days: int | None = None) -> int:
    return purge_expired(DjangoRetention(), timezone.now() + after, general_days, worker=as_worker)


def exists(conversation_id: UUID) -> bool:
    with as_worker():
        return Conversation.objects.filter(id=conversation_id).exists()


def keep_for(days: int | None, departments: set[UUID]) -> None:
    Department.objects.filter(id__in=departments).update(retention_days=days)


class TestWritingModel:
    def test_blocked_departments_never_reach_the_model(
        self, corpus: Corpus, model: FakeChat
    ) -> None:
        carmen = user_id("carmen")
        asked = api.ask(carmen, QUESTION)
        Department.objects.update(writing_allowed=False)
        api.write(carmen, api.request_written(carmen, asked.exchange.question_id))
        exchange = api.written_exchange(carmen, asked.exchange.question_id)[1]
        assert exchange.written is not None
        assert exchange.written.status is Status.BLOCKED
        assert model.requests == []
        # Las frases exactas siguen ahí.
        assert exchange.answer is not None
        assert exchange.answer.status is Status.ANSWERED

    def test_other_departments_do_not_matter(self, corpus: Corpus, model: FakeChat) -> None:
        carmen = user_id("carmen")
        asked = api.ask(carmen, QUESTION)
        cited = cited_departments(carmen, asked.conversation_id)
        Department.objects.exclude(id__in=cited).update(writing_allowed=False)
        api.write(carmen, api.request_written(carmen, asked.exchange.question_id))
        exchange = api.written_exchange(carmen, asked.exchange.question_id)[1]
        assert exchange.written is not None
        assert exchange.written.status is Status.ANSWERED
        assert len(model.requests) == 1


class TestRetention:
    def test_a_conversation_lasts_as_long_as_its_departments_allow(self, corpus: Corpus) -> None:
        carmen = user_id("carmen")
        asked = api.ask(carmen, QUESTION)
        assert asked.exchange.answer is not None
        api.rate(carmen, asked.exchange.answer.id, helpful=True)
        keep_for(30, cited_departments(carmen, asked.conversation_id))
        assert purge(timedelta(days=29)) == 0
        assert exists(asked.conversation_id)
        assert purge(timedelta(days=31)) == 1
        assert not exists(asked.conversation_id)
        with as_worker():
            assert not Message.objects.filter(conversation_id=asked.conversation_id).exists()
            assert not Feedback.objects.filter(message_id=asked.exchange.answer.id).exists()
            assert not RetrievalRun.objects.filter(message_id=asked.exchange.answer.id).exists()
            assert not Citation.objects.filter(message_id=asked.exchange.answer.id).exists()

    def test_the_shortest_period_wins(self, corpus: Corpus) -> None:
        carmen = user_id("carmen")
        first = api.ask(carmen, QUESTION)
        again = api.ask(carmen, OTHER, conversation_id=first.conversation_id)
        assert again.conversation_id == first.conversation_id
        both = cited_departments(carmen, first.conversation_id)
        assert len(both) == 2
        keep_for(365, both)
        shortest = next(iter(both))
        keep_for(30, {shortest})
        assert purge(timedelta(days=31)) == 1
        assert not exists(first.conversation_id)

    def test_departments_without_a_period_keep_their_conversations(self, corpus: Corpus) -> None:
        carmen = user_id("carmen")
        asked = api.ask(carmen, QUESTION)
        assert purge(timedelta(days=5000), general_days=30) == 0
        assert exists(asked.conversation_id)

    def test_the_last_message_counts(self, corpus: Corpus) -> None:
        carmen = user_id("carmen")
        asked = api.ask(carmen, QUESTION)
        keep_for(30, cited_departments(carmen, asked.conversation_id))
        with acting_as(carmen):
            Conversation.objects.filter(id=asked.conversation_id).update(
                created_at=timezone.now() - timedelta(days=400)
            )
        assert purge(timedelta(days=29)) == 0
        assert exists(asked.conversation_id)

    def test_conversations_without_citations_use_the_general_period(self, corpus: Corpus) -> None:
        carmen = user_id("carmen")
        nowhere = frozenset({ensure_department("Sin documentos", "sin-documentos")[0]})
        asked = api.ask(carmen, NOWHERE, department_ids=nowhere)
        assert cited_departments(carmen, asked.conversation_id) == set()
        assert purge(timedelta(days=5000)) == 0
        assert purge(timedelta(days=9), general_days=10) == 0
        assert purge(timedelta(days=11), general_days=10) == 1
        assert not exists(asked.conversation_id)

    def test_the_periodic_task_uses_the_general_setting(
        self, corpus: Corpus, settings: Settings, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        carmen = user_id("carmen")
        nowhere = frozenset({ensure_department("Sin documentos", "sin-documentos")[0]})
        asked = api.ask(carmen, NOWHERE, department_ids=nowhere)
        later = timezone.now() + timedelta(days=11)
        monkeypatch.setattr(timezone, "now", lambda: later)
        settings.CHAT_RETENTION_DAYS = None
        assert tasks.purge() == 0
        settings.CHAT_RETENTION_DAYS = 10
        assert tasks.purge() == 1
        assert not exists(asked.conversation_id)
