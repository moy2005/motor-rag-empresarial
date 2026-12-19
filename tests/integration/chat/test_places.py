"""Elegir en qué departamentos se busca: limita, pero nunca da permiso (ADR 0025)."""

from uuid import UUID, uuid4

import pytest

from motor_rag.access.api import active_departments, ensure_department
from motor_rag.chat import api
from motor_rag.chat.api import Exchange, Status
from motor_rag.evaluation.application.load import LoadReport
from motor_rag.evaluation.infrastructure.files import Corpus
from motor_rag.retrieval.api import Passage, passages_by_id
from tests.integration.chat.support import login, user_id

pytestmark = pytest.mark.django_db

URL = "/preguntar/"
HTMX = {"HX-Request": "true"}
QUESTION = "¿Cuál es el máximo de un gasto pagado con caja chica?"


@pytest.fixture
def corpus(loaded_corpus: tuple[Corpus, LoadReport]) -> Corpus:
    return loaded_corpus[0]


def department(name: str) -> UUID:
    return next(d for d, found in active_departments() if found == f"{name} (eval)")


def cited(who: UUID, exchange: Exchange, *, written: bool = False) -> list[Passage]:
    answer = exchange.written if written else exchange.answer
    assert answer is not None
    ids = [q.chunk_id for q in answer.quotes if q.chunk_id]
    assert ids
    return list(passages_by_id(who, ids).values())


def test_answers_only_from_the_chosen_departments(corpus: Corpus) -> None:
    ernesto = user_id("ernesto")
    finance, people = department("Finanzas"), department("Recursos Humanos")
    for chosen in ({people}, {finance}, {people, finance}):
        asked = api.ask(ernesto, QUESTION, department_ids=frozenset(chosen))
        assert {p.department_id for p in cited(ernesto, asked.exchange)} <= chosen
        assert {p.id for p in asked.exchange.places} == chosen


def test_the_written_answer_searches_in_the_same_place(corpus: Corpus) -> None:
    ernesto, people = user_id("ernesto"), department("Recursos Humanos")
    asked = api.ask(ernesto, QUESTION, department_ids=frozenset({people}))
    question_id = asked.exchange.question_id
    for _ in range(2):  # también «otra versión»
        api.write(ernesto, api.request_written(ernesto, question_id))
        exchange = api.written_exchange(ernesto, question_id)[1]
        found = cited(ernesto, exchange, written=True)
        assert {p.department_id for p in found} == {people}


def test_choosing_a_department_gives_no_access(corpus: Corpus) -> None:
    """Lucía no es de Finanzas: elegirlo no le muestra lo restringido."""
    lucia, finance = user_id("lucia"), department("Finanzas")
    question = "tabulador de sueldos nivel N4 máximo"
    free = api.ask(lucia, question).exchange
    for place in (finance, department("Recursos Humanos")):
        limited = api.ask(lucia, question, department_ids=frozenset({place})).exchange
        for exchange in (free, limited):
            assert exchange.answer is not None
            assert all("Tabulador" not in q.title for q in exchange.answer.quotes)
    empty, _ = ensure_department("Sin documentos", "sin-documentos")
    nowhere = api.ask(lucia, question, department_ids=frozenset({empty}))
    assert nowhere.exchange.answer is not None
    assert nowhere.exchange.answer.status is Status.NO_EVIDENCE


def test_the_page_remembers_where_it_searched(corpus: Corpus) -> None:
    client, people = login("carmen"), str(department("Recursos Humanos"))
    fresh = client.get(URL).content.decode()
    assert 'name="donde"' in fresh
    assert " checked" not in fresh
    opened = client.post(URL, {"pregunta": QUESTION, "donde": [people]}, headers=HTMX)
    url = opened["HX-Location"]
    page = client.get(url).content.decode()
    assert "Busqué solo en: Recursos Humanos (eval)." in page
    assert f'value="{people}" checked' in page
    assert page.count(" checked") == 1
    # Sin marcas vuelve a buscar en todos.
    follow = client.post(url, {"pregunta": "¿Para qué sirve el formato FIN-07?"}, headers=HTMX)
    assert "Busqué solo en" not in follow.content.decode()
    assert " checked" not in client.get(url).content.decode()


def test_a_department_out_of_the_list_is_an_error(corpus: Corpus) -> None:
    client = login("carmen")
    data = {"pregunta": QUESTION, "donde": [str(uuid4())]}
    page = client.post(URL, data)
    assert page.status_code == 422
    assert "Elige departamentos de la lista." in page.content.decode()
    partial = client.post(URL, data, headers=HTMX)
    assert partial["HX-Retarget"] == "#pregunta-error"
    assert api.recent_conversations(user_id("carmen")) == []
