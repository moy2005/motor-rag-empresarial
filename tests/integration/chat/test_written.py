"""Respuesta escrita: con y sin JavaScript, sus límites y lo que nunca debe mostrar."""

import asyncio
import threading
import time
from collections.abc import Callable
from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from asgiref.sync import async_to_sync
from django.db import DatabaseError, transaction
from django.utils import timezone
from pytest_django.fixtures import Settings

from motor_rag.access.api import acting_as
from motor_rag.access.models import Membership
from motor_rag.ai.api import (
    AIError,
    AIQuotaExceededError,
    AIUnavailableError,
    ChatRequest,
    FakeChat,
)
from motor_rag.ai.infrastructure.fake import copy_first_passage
from motor_rag.ai.models import AICall
from motor_rag.chat import api
from motor_rag.chat.api import AlreadyWritingError, DailyAnswersSpentError, Exchange, Status
from motor_rag.chat.domain.prompts import NOT_FOUND
from motor_rag.chat.interface import consumers
from motor_rag.chat.interface.consumers import WrittenAnswerConsumer
from motor_rag.chat.models import Citation, GenerationRun, Message
from motor_rag.evaluation.application.load import LoadReport
from motor_rag.evaluation.infrastructure.files import Corpus
from motor_rag.identity.models import User
from motor_rag.shared.domain.errors import NotFoundError
from tests.integration.chat.support import login, user_id

pytestmark = pytest.mark.django_db

QUESTION = "¿Cuál es el máximo de un gasto pagado con caja chica?"
HTMX = {"HX-Request": "true"}


@pytest.fixture
def corpus(loaded_corpus: tuple[Corpus, LoadReport]) -> Corpus:
    return loaded_corpus[0]


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> Callable[[Callable[[ChatRequest], str]], FakeChat]:
    """Cambia lo que contesta el modelo simulado."""

    def use(reply: Callable[[ChatRequest], str]) -> FakeChat:
        fake = FakeChat(reply)
        monkeypatch.setattr(api, "chat_provider", lambda: fake)
        return fake

    return use


def asked(who: UUID, question: str = QUESTION) -> tuple[UUID, UUID]:
    result = api.ask(who, question)
    return result.conversation_id, result.exchange.question_id


def written(who: UUID, question_id: UUID) -> Exchange:
    api.write(who, api.request_written(who, question_id))
    return api.written_exchange(who, question_id)[1]


def status_of(exchange: Exchange) -> Status | None:
    return exchange.written.status if exchange.written else None


class TestWriting:
    def test_the_answer_cites_exact_phrases_and_records_the_spend(self, corpus: Corpus) -> None:
        carmen = user_id("carmen")
        conversation_id, question_id = asked(carmen)
        exchange = written(carmen, question_id)
        assert exchange.written is not None
        assert exchange.written.status is Status.ANSWERED
        assert exchange.written.quotes
        assert exchange.written.blocks
        # La respuesta con frases copiadas sigue ahí.
        assert exchange.answer is not None
        assert exchange.answer.quotes
        [call] = AICall.objects.filter(user_id=carmen, purpose="chat.answer")
        assert call.purpose == "chat.answer"
        assert call.neurons is not None
        assert 0 < call.neurons < call.reserved
        with acting_as(carmen):
            run = GenerationRun.objects.get(message_id=exchange.written.id)
            assert (run.prompt, run.finish_reason, run.call_id) == ("respuesta-v1", "stop", call.id)
        _, exchanges = api.conversation(carmen, conversation_id)
        assert exchanges[0] == exchange

    def test_another_version_replaces_it_only_if_it_works(self, corpus: Corpus, model: Any) -> None:
        carmen = user_id("carmen")
        _, question_id = asked(carmen)
        first = written(carmen, question_id).written
        fake = model(lambda _: "Sin citas.")
        second = written(carmen, question_id)
        assert second.written == first
        assert second.last_try is Status.UNVERIFIED
        assert fake.requests[0].temperature > 0.5

    @pytest.mark.parametrize(
        ("reply", "expected"),
        [
            (NOT_FOUND, Status.NO_EVIDENCE),
            ("Son 987,654 pesos [1].", Status.UNVERIFIED),
            ("Lo dice el reglamento [40].", Status.UNVERIFIED),
        ],
    )
    def test_unsupported_text_is_never_kept(
        self, corpus: Corpus, model: Any, reply: str, expected: Status
    ) -> None:
        carmen = user_id("carmen")
        _, question_id = asked(carmen)
        model(lambda _: reply)
        exchange = written(carmen, question_id)
        assert status_of(exchange) is expected
        with acting_as(carmen):
            assert not Message.objects.filter(mode="written").exclude(content="").exists()

    @pytest.mark.parametrize(
        ("error", "expected"),
        [(AIUnavailableError(), Status.FAILED), (AIQuotaExceededError(), Status.LIMITED)],
    )
    def test_a_failing_model_costs_nothing(
        self, corpus: Corpus, model: Any, error: AIError, expected: Status
    ) -> None:
        def fail(_request: ChatRequest) -> str:
            raise error

        carmen = user_id("carmen")
        _, question_id = asked(carmen)
        before = api.writing_quota(carmen).left
        model(fail)
        assert status_of(written(carmen, question_id)) is expected
        assert api.writing_quota(carmen).left == before

    def test_losing_a_source_while_writing_discards_the_answer(
        self, corpus: Corpus, model: Any
    ) -> None:
        carmen = user_id("carmen")
        _, question_id = asked(carmen)
        writing = api.writer(carmen, api.request_written(carmen, question_id))
        assert writing.start(timezone.now())
        writing.read(threading.Event())
        Membership.objects.filter(user_id=carmen).delete()
        writing.finish()
        with acting_as(carmen):
            row = Message.objects.get(mode="written")
            assert (row.status, row.content) == ("unverified", "")
            assert not Citation.objects.filter(message=row).exists()

    def test_revoked_sources_hide_the_written_answer(self, corpus: Corpus) -> None:
        carmen = user_id("carmen")
        _, question_id = asked(carmen)
        assert status_of(written(carmen, question_id)) is Status.ANSWERED
        Membership.objects.filter(user_id=carmen).delete()
        _, exchange = api.written_exchange(carmen, question_id)
        assert exchange.written is not None
        assert exchange.written.revoked
        assert exchange.written.blocks == ()
        assert exchange.written.quotes == ()

    def test_the_model_only_gets_readable_passages(self, corpus: Corpus, model: Any) -> None:
        fake = model(lambda _: NOT_FOUND)
        lucia = user_id("lucia")
        _, question_id = asked(lucia, "tabulador de sueldos nivel N4 máximo")
        written(lucia, question_id)
        assert "<pasaje " in fake.requests[-1].user
        assert "Tabulador de sueldos" not in fake.requests[-1].user
        assert "105,000" not in fake.requests[-1].user


class TestLimits:
    def test_each_person_has_a_daily_limit(self, corpus: Corpus, settings: Settings) -> None:
        settings.AI_CHAT_DAILY_ANSWERS = 1
        carmen, lucia = user_id("carmen"), user_id("lucia")
        _, question_id = asked(carmen)
        written(carmen, question_id)
        with pytest.raises(DailyAnswersSpentError):
            api.request_written(carmen, question_id)
        assert api.writing_quota(lucia).left == 1
        # Al día siguiente vuelve a tener.
        AICall.objects.update(created_at=timezone.now() - timedelta(days=1))
        assert api.writing_quota(carmen).left == 1

    def test_everyone_shares_the_neurons(self, corpus: Corpus, settings: Settings) -> None:
        carmen = user_id("carmen")
        _, question_id = asked(carmen)
        # Alcanza para pedirla, pero no para lo que podría gastar.
        settings.AI_CHAT_DAILY_NEURONS = 5
        assert status_of(written(carmen, question_id)) is Status.LIMITED
        assert not AICall.objects.filter(purpose="chat.answer").exists()
        settings.AI_CHAT_DAILY_NEURONS = 0
        assert api.writing_quota(carmen).left == 0

    def test_one_at_a_time(self, corpus: Corpus) -> None:
        carmen = user_id("carmen")
        _, first = asked(carmen)
        _, second = asked(carmen, "¿Cómo se reponen los fondos de caja chica?")
        message_id = api.request_written(carmen, first)
        assert api.request_written(carmen, first) == message_id  # doble clic
        with pytest.raises(AlreadyWritingError):
            api.request_written(carmen, second)
        # Una que se quedó a medias hace rato ya no estorba, y no se puede retomar.
        with acting_as(carmen):
            old = timezone.now() - timedelta(minutes=3)
            Message.objects.filter(id=message_id).update(created_at=old)
        api.write(carmen, message_id)
        assert status_of(api.written_exchange(carmen, first)[1]) is Status.INTERRUPTED
        assert api.request_written(carmen, second)


class TestSecurity:
    def test_someone_elses_question_does_not_exist(self, corpus: Corpus) -> None:
        carmen, lucia = user_id("carmen"), user_id("lucia")
        _, question_id = asked(carmen)
        with pytest.raises(NotFoundError):
            api.request_written(lucia, question_id)
        message_id = api.request_written(carmen, question_id)
        with pytest.raises(NotFoundError):
            api.written_exchange(lucia, message_id)
        api.write(lucia, message_id)  # no la encuentra: no hace nada
        assert status_of(api.written_exchange(carmen, message_id)[1]) is Status.PENDING
        client = login("lucia")
        assert client.post(f"/preguntar/escrita/{question_id}/").status_code == 404

    def test_the_run_belongs_to_the_author(self, corpus: Corpus) -> None:
        carmen, lucia = user_id("carmen"), user_id("lucia")
        _, question_id = asked(carmen)
        exchange = written(carmen, question_id)
        assert exchange.written is not None
        assert exchange.answer is not None
        with acting_as(lucia):
            assert not GenerationRun.objects.exists()
            call = AICall.objects.create(
                user_id=lucia, purpose="chat.answer", model="x", reserved=1
            )
            with pytest.raises(DatabaseError), transaction.atomic():
                GenerationRun.objects.create(
                    message_id=exchange.answer.id,
                    call=call,
                    prompt="x",
                    duration_ms=1,
                )


class TestPages:
    def test_without_javascript(self, corpus: Corpus) -> None:
        client = login("carmen")
        conversation_id, question_id = asked(user_id("carmen"))
        page = client.get(f"/preguntar/{conversation_id}/").content.decode()
        assert "Escribir la respuesta" in page
        assert "Te quedan 40 hoy." in page
        response = client.post(f"/preguntar/escrita/{question_id}/")
        assert response["Location"] == f"/preguntar/{conversation_id}/#escrita-{question_id}"
        page = client.get(f"/preguntar/{conversation_id}/").content.decode()
        assert "Respuesta escrita por la IA" in page
        assert "Frases que la respaldan" in page
        assert "Otra versión" in page
        assert "ws-connect" not in page

    def test_htmx_waits_for_the_websocket(self, corpus: Corpus) -> None:
        client = login("carmen")
        _, question_id = asked(user_id("carmen"))
        body = client.post(f"/preguntar/escrita/{question_id}/", headers=HTMX).content.decode()
        assert "<html" not in body
        assert 'hx-ext="ws" ws-connect="/ws/preguntar/' in body
        assert "Detener" in body
        assert 'aria-busy="true"' in body

    def test_refusals_are_explained(self, corpus: Corpus, settings: Settings) -> None:
        client = login("carmen")
        conversation_id, question_id = asked(user_id("carmen"))
        settings.AI_CHAT_DAILY_ANSWERS = 0
        page = client.get(f"/preguntar/{conversation_id}/").content.decode()
        assert "Se acabaron las respuestas escritas de hoy. Se renuevan a las 18:00." in page
        assert "Escribir la respuesta" not in page
        full = client.post(f"/preguntar/escrita/{question_id}/")
        assert full.status_code == 429
        assert DailyAnswersSpentError.title in full.content.decode()
        partial = client.post(f"/preguntar/escrita/{question_id}/", headers=HTMX)
        assert partial.status_code == 200
        assert DailyAnswersSpentError.title in partial.content.decode()

    def test_the_text_is_escaped(self, corpus: Corpus, model: Any) -> None:
        def attack(request: ChatRequest) -> str:
            copied = copy_first_passage(request).removesuffix(" [1]")
            return f"<script>alert(1)</script> [x](https://malo.test) {copied} [1]"

        client = login("carmen")
        conversation_id, question_id = asked(user_id("carmen"))
        model(attack)
        client.post(f"/preguntar/escrita/{question_id}/")
        page = client.get(f"/preguntar/{conversation_id}/").content.decode()
        assert "<script>alert(1)" not in page
        assert 'href="https://malo.test' not in page

    def test_follow_up_questions_are_completed(self, corpus: Corpus, model: Any) -> None:
        carmen = user_id("carmen")
        conversation_id, _ = asked(carmen)
        fake = model(lambda _: "¿Cómo se repone el fondo de caja chica?")
        follow = api.ask(carmen, "¿Y cómo se repone?", conversation_id=conversation_id)
        assert follow.exchange.understood == "¿Cómo se repone el fondo de caja chica?"
        assert QUESTION in fake.requests[0].user
        page = login("carmen").get(f"/preguntar/{conversation_id}/").content.decode()
        assert "La entendí como: «¿Cómo se repone el fondo de caja chica?»" in page


class Recorder(WrittenAnswerConsumer):
    """El consumidor sin red: guarda lo que mandaría al navegador."""

    def __init__(self, user: Any, message_id: UUID) -> None:
        super().__init__()
        self.scope = {"user": user, "url_route": {"kwargs": {"message_id": message_id}}}
        self.sent: list[str] = []
        self.accepted = False
        self.closed: int | None = None

    async def accept(self, *_args: Any, **_kwargs: Any) -> None:
        self.accepted = True

    async def send(self, text_data: str | None = None, **_kwargs: Any) -> None:
        self.sent.append(text_data or "")

    async def close(self, code: Any = None, reason: Any = None) -> None:
        self.closed = code


async def run(consumer: Recorder, *, then: str = "") -> None:
    await consumer.connect()
    if then == "stop":
        await consumer.receive(text_data="{}")
    elif then == "leave":
        await consumer.disconnect(1001)
    await asyncio.gather(*consumers._running)


def person(key: str) -> User:
    return User.objects.get(id=user_id(key))


class TestWebSocket:
    @pytest.fixture(autouse=True)
    def keep_the_connection(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Channels cierra la conexión tras cada consulta; aquí todas comparten la transacción
        de la prueba."""
        monkeypatch.setattr("channels.db.close_old_connections", lambda: None)

    def test_the_answer_arrives_and_the_connection_ends(self, corpus: Corpus, model: Any) -> None:
        def slowly(request: ChatRequest) -> str:
            time.sleep(0.2)  # más que una vuelta de la pantalla
            return copy_first_passage(request)

        carmen = user_id("carmen")
        _, question_id = asked(carmen)
        model(slowly)
        message_id = api.request_written(carmen, question_id)
        consumer = Recorder(person("carmen"), message_id)
        async_to_sync(run)(consumer)
        assert consumer.accepted
        assert consumer.closed == consumers.DONE
        assert f'id="escribiendo-{message_id}"' in consumer.sent[0]
        last = consumer.sent[-1]
        assert f'id="escrita-{question_id}"' in last
        assert 'hx-swap-oob="true"' in last
        assert "Otra versión" in last
        assert "ws-connect" not in last
        # Reconectarse después solo muestra cómo quedó.
        again = Recorder(person("carmen"), message_id)
        async_to_sync(run)(again)
        assert len(again.sent) == 1
        assert AICall.objects.filter(purpose="chat.answer").count() == 1

    @pytest.mark.parametrize("then", ["stop", "leave"])
    def test_stopping_keeps_what_was_written(self, corpus: Corpus, model: Any, then: str) -> None:
        carmen = user_id("carmen")
        _, question_id = asked(carmen)
        message_id = api.request_written(carmen, question_id)
        consumer = Recorder(person("carmen"), message_id)
        async_to_sync(run)(consumer, then=then)
        _, exchange = api.written_exchange(carmen, message_id)
        assert status_of(exchange) is Status.INTERRUPTED
        assert AICall.objects.get(purpose="chat.answer").neurons is not None
        if then == "stop":
            assert "La respuesta quedó a la mitad" in consumer.sent[-1]
        else:
            assert consumer.sent == []

    def test_an_unexpected_failure_is_saved_and_shown(
        self, corpus: Corpus, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def broken(*_args: object) -> None:
            raise RuntimeError

        carmen = user_id("carmen")
        _, question_id = asked(carmen)
        message_id = api.request_written(carmen, question_id)
        monkeypatch.setattr(api, "_find", broken)
        consumer = Recorder(person("carmen"), message_id)
        async_to_sync(run)(consumer)
        assert "La IA no respondió" in consumer.sent[-1]
        assert consumer.closed == consumers.DONE

    def test_strangers_are_turned_away(self, corpus: Corpus) -> None:
        carmen = user_id("carmen")
        _, question_id = asked(carmen)
        message_id = api.request_written(carmen, question_id)
        outsider = Recorder(person("lucia"), message_id)
        async_to_sync(run)(outsider)
        anonymous = Recorder(None, message_id)
        async_to_sync(run)(anonymous)
        assert (outsider.closed, anonymous.closed) == (
            consumers.NOT_FOUND,
            consumers.UNAUTHENTICATED,
        )
        assert outsider.sent == anonymous.sent == []
        assert not outsider.accepted
        assert status_of(api.written_exchange(carmen, message_id)[1]) is Status.PENDING
