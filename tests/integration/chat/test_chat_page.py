"""Pantalla «Preguntar»: sin JavaScript, con HTMX y sin mostrar nada ajeno."""

import re

import pytest
from django.test import Client

from motor_rag.ai.api import AIError, AIQuotaExceededError, AIUnavailableError, FakeEmbeddings
from motor_rag.chat import api
from motor_rag.chat.api import QuestionTooLongError
from motor_rag.chat.interface import views
from motor_rag.evaluation.application.load import LoadReport
from motor_rag.evaluation.infrastructure.files import Corpus
from motor_rag.retrieval import api as retrieval
from tests.integration.chat.support import login, user_id

pytestmark = pytest.mark.django_db

URL = "/preguntar/"
HTMX = {"HX-Request": "true"}
QUESTION = "¿Para qué sirve el formato FIN-07?"


@pytest.fixture
def corpus(loaded_corpus: tuple[Corpus, LoadReport]) -> Corpus:
    return loaded_corpus[0]


def test_anonymous_goes_to_login() -> None:
    response = Client().get(URL)
    assert response.status_code == 302
    assert "/entrar/" in response["Location"]


def test_home_and_menu_lead_to_the_chat(corpus: Corpus) -> None:
    client = login("carmen")
    assert client.get("/")["Location"] == URL
    page = client.get(URL).content.decode()
    assert 'href="/preguntar/" aria-current="page"' in page
    assert "¿Qué necesitas saber?" in page
    assert "Aquí verás tus preguntas anteriores." in page


def test_ask_without_javascript(corpus: Corpus) -> None:
    client = login("carmen")
    response = client.post(URL, {"pregunta": QUESTION})
    assert response.status_code == 302
    location = response["Location"]
    assert re.fullmatch(r"/preguntar/[0-9a-f-]{36}/#p-[0-9a-f-]{36}", location)
    page = client.get(location.split("#")[0]).content.decode()
    assert '<h2 class="question"' in page
    # Con la IA simulada la frase elegida puede variar; con la real es la del formato.
    assert '<mark class="evidence">' in page
    assert "Fuentes" in page
    assert 'href="/biblioteca/' in page
    assert 'aria-current="page">¿Para qué sirve el formato FIN-07?</a>' in page


def test_htmx_opens_the_conversation_and_then_adds_to_it(corpus: Corpus) -> None:
    client = login("carmen")
    first = client.post(URL, {"pregunta": QUESTION}, headers=HTMX)
    assert first.status_code == 204
    conversation = first["HX-Location"]
    follow = client.post(conversation, {"pregunta": "¿Dónde entrego el formato?"}, headers=HTMX)
    body = follow.content.decode()
    assert follow.status_code == 200
    assert "<html" not in body
    assert body.lstrip().startswith('<article class="exchange"')
    assert "¿Dónde entrego el formato?" in body
    assert 'id="pregunta"' in body
    assert 'hx-swap-oob="true"' in body
    assert client.get(conversation).content.decode().count('<article class="exchange"') == 2


def test_errors_with_and_without_javascript(corpus: Corpus) -> None:
    client = login("carmen")
    page = client.post(URL, {"pregunta": "   "})
    assert page.status_code == 422
    assert "Escribe tu pregunta." in page.content.decode()
    partial = client.post(URL, {"pregunta": "x" * 501}, headers=HTMX)
    assert partial["HX-Retarget"] == "#pregunta-error"
    assert "La pregunta puede tener hasta 500 caracteres." in partial.content.decode()
    assert api.recent_conversations(user_id("carmen")) == []


def test_a_rule_broken_after_the_form_is_shown_as_an_error(
    corpus: Corpus, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise QuestionTooLongError

    monkeypatch.setattr(views, "ask", refuse)
    page = login("carmen").post(URL, {"pregunta": "¿Algo?"})
    assert page.status_code == 422
    assert QuestionTooLongError.title in page.content.decode()


def test_someone_elses_conversation_does_not_exist(corpus: Corpus) -> None:
    asked = api.ask(user_id("lucia"), "¿Cuántos días de vacaciones me tocan?")
    url = f"{URL}{asked.conversation_id}/"
    client = login("carmen")
    assert client.get(url).status_code == 404
    assert client.post(url, {"pregunta": "¿Y después?"}).status_code == 404


def test_never_quotes_what_the_person_cannot_read(corpus: Corpus) -> None:
    client = login("lucia")
    response = client.post(URL, {"pregunta": "tabulador de sueldos nivel N4 máximo"})
    page = client.get(response["Location"].split("#")[0]).content
    assert b"Tabulador de sueldos" not in page
    assert b"105,000" not in page


class NoAI(FakeEmbeddings):
    def __init__(self, error: AIError) -> None:
        super().__init__()
        self.error = error

    def embed(self, texts: list[str]) -> list[list[float]]:
        raise self.error


@pytest.mark.parametrize(
    ("error", "title"),
    [
        (AIUnavailableError(), "La búsqueda por significado no respondió."),
        (AIQuotaExceededError(), "Se agotó la cuota diaria de la IA."),
    ],
)
def test_without_ai_it_answers_and_says_so(
    corpus: Corpus, monkeypatch: pytest.MonkeyPatch, error: AIError, title: str
) -> None:
    for module in (api, retrieval):
        monkeypatch.setattr(module, "embedding_provider", lambda *_, **__: NoAI(error))
    client = login("carmen")
    # La primera pregunta abre otra página: el aviso no se debe perder en el camino.
    location = client.post(URL, {"pregunta": QUESTION}, headers=HTMX)["HX-Location"]
    first = client.get(location).content.decode()
    second = client.post(location, {"pregunta": QUESTION}, headers=HTMX).content.decode()
    for page in (first, second):
        assert title in page
        assert "Elegí las frases solo por las palabras de tu pregunta." in page
        assert '<mark class="evidence">' in page
    assert title not in client.get(location).content.decode()
