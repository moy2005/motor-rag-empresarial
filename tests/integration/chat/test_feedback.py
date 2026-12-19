"""«¿Te sirvió?» en las respuestas: quién puede opinar y qué queda guardado (ADR 0025)."""

from uuid import UUID, uuid4

import pytest
from django.db import DatabaseError, transaction

from motor_rag.access.api import acting_as
from motor_rag.chat import api
from motor_rag.chat.api import Reason, Vote
from motor_rag.chat.models import Feedback, MessageDepartment, RetrievalRun
from motor_rag.evaluation.application.load import LoadReport
from motor_rag.evaluation.infrastructure.files import Corpus
from motor_rag.retrieval.api import ABSTENTION_FEATURES
from motor_rag.shared.domain.errors import NotFoundError
from tests.integration.chat.support import login, user_id

pytestmark = pytest.mark.django_db

QUESTION = "¿Cuál es el máximo de un gasto pagado con caja chica?"
HTMX = {"HX-Request": "true"}


@pytest.fixture
def corpus(loaded_corpus: tuple[Corpus, LoadReport]) -> Corpus:
    return loaded_corpus[0]


def asked(who: UUID) -> tuple[UUID, UUID, UUID]:
    """La conversación, la pregunta y su respuesta."""
    result = api.ask(who, QUESTION)
    assert result.exchange.answer is not None
    return result.conversation_id, result.exchange.question_id, result.exchange.answer.id


def test_a_vote_keeps_the_signals_of_its_search(corpus: Corpus) -> None:
    """Es lo que hace falta para reentrenar: la señal y si sirvió, sin la pregunta."""
    carmen = user_id("carmen")
    _, _, answer_id = asked(carmen)
    api.rate(carmen, answer_id, helpful=False, reason=Reason.OFF_TOPIC)
    with acting_as(carmen):
        run = RetrievalRun.objects.get(message_id=answer_id)
        assert not Feedback.objects.get(message_id=answer_id).helpful
    assert set(ABSTENTION_FEATURES) <= set(run.signals)
    assert run.embedding_model.count("/") >= 1
    assert all(isinstance(value, int | float) for value in run.signals.values())


def test_the_last_vote_counts(corpus: Corpus) -> None:
    carmen = user_id("carmen")
    conversation_id, _, answer_id = asked(carmen)
    why = {"reason": Reason.INCOMPLETE, "comment": "Falta el límite por día"}
    api.rate(carmen, answer_id, helpful=False, **why)  # type: ignore[arg-type]
    # Repetir «No» no borra el motivo; «Sí», sí.
    _, again = api.rate(carmen, answer_id, helpful=False)
    assert again == Vote(False, Reason.INCOMPLETE, "Falta el límite por día")
    api.rate(carmen, answer_id, helpful=True)
    answer = api.conversation(carmen, conversation_id)[1][0].answer
    assert answer is not None
    assert answer.vote == Vote(True)


def test_only_own_answers_can_be_rated(corpus: Corpus) -> None:
    carmen, lucia = user_id("carmen"), user_id("lucia")
    _, question_id, answer_id = asked(carmen)
    with pytest.raises(NotFoundError):
        api.rate(lucia, answer_id, helpful=True)
    for other in (question_id, uuid4()):
        with pytest.raises(NotFoundError):
            api.rate(carmen, other, helpful=True)
    assert login("lucia").post(f"/preguntar/voto/{answer_id}/", {"sirvio": "si"}).status_code == 404


def test_the_database_refuses_what_is_not_own(corpus: Corpus) -> None:
    """RLS sola detiene a otra persona, y no acepta opiniones sobre preguntas."""
    carmen, lucia = user_id("carmen"), user_id("lucia")
    _, question_id, answer_id = asked(carmen)
    api.rate(carmen, answer_id, helpful=True)
    with acting_as(lucia):
        assert not Feedback.objects.exists()
        assert not RetrievalRun.objects.exists()
        assert not MessageDepartment.objects.exists()
        with pytest.raises(DatabaseError), transaction.atomic():
            Feedback.objects.create(message_id=answer_id, helpful=True)
    with acting_as(carmen), pytest.raises(DatabaseError), transaction.atomic():
        Feedback.objects.create(message_id=question_id, helpful=True)
    assert not Feedback.objects.exists()


def test_vote_without_javascript(corpus: Corpus) -> None:
    conversation_id, _, answer_id = asked(user_id("carmen"))
    client = login("carmen")
    url, page = f"/preguntar/voto/{answer_id}/", f"/preguntar/{conversation_id}/"
    assert "¿Te sirvieron estas frases?" in client.get(page).content.decode()
    response = client.post(url, {"sirvio": "no"})
    assert response["Location"] == f"{page}#voto-{answer_id}"
    body = client.get(page).content.decode()
    assert "cuéntanos qué falló" in body
    assert f'id="motivo-{answer_id}"' in body
    client.post(url, {"sirvio": "no", "motivo": "wrong", "comentario": "Cambió en julio"})
    body = client.get(page).content.decode()
    assert "Anotamos: «El dato está mal o ya cambió»" in body
    assert f'id="motivo-{answer_id}"' not in body


def test_vote_with_htmx(corpus: Corpus) -> None:
    _, _, answer_id = asked(user_id("carmen"))
    client = login("carmen")
    body = client.post(
        f"/preguntar/voto/{answer_id}/", {"sirvio": "si"}, headers=HTMX
    ).content.decode()
    assert "<html" not in body
    assert f'id="voto-{answer_id}"' in body
    assert "Gracias" in body
    assert body.count('aria-pressed="true"') == 1


def test_the_written_answer_has_its_own_vote(corpus: Corpus) -> None:
    carmen = user_id("carmen")
    conversation_id, question_id, answer_id = asked(carmen)
    api.write(carmen, api.request_written(carmen, question_id))
    written = api.written_exchange(carmen, question_id)[1].written
    assert written is not None
    client = login("carmen")
    body = client.post(
        f"/preguntar/voto/{written.id}/", {"sirvio": "no", "de": "escrita"}, headers=HTMX
    ).content.decode()
    assert "¿Te sirvió esta respuesta?" in body
    exchange = api.conversation(carmen, conversation_id)[1][0]
    assert exchange.written is not None
    assert exchange.written.vote == Vote(False)
    assert exchange.answer is not None
    assert exchange.answer.id == answer_id
    assert exchange.answer.vote is None


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"sirvio": "quizá"},
        {"sirvio": "no", "motivo": "x"},
        {"sirvio": "no", "comentario": "x" * 501},
    ],
)
def test_a_malformed_vote_is_refused(corpus: Corpus, data: dict[str, str]) -> None:
    _, _, answer_id = asked(user_id("carmen"))
    assert login("carmen").post(f"/preguntar/voto/{answer_id}/", data).status_code == 400
