"""«¿Te sirvió?» en la búsqueda: se guardan las señales, nunca la pregunta (ADR 0025)."""

import re
from datetime import timedelta
from uuid import UUID

import pytest
from django.db import DatabaseError, connection, transaction

from motor_rag.access.api import acting_as
from motor_rag.evaluation.application.load import LoadReport
from motor_rag.evaluation.infrastructure.files import Corpus
from motor_rag.identity.models import User
from motor_rag.retrieval.api import (
    ABSTENTION_FEATURES,
    SearchResult,
    VoteExpiredError,
    search,
    vote,
    vote_ticket,
)
from motor_rag.retrieval.infrastructure import feedback
from motor_rag.retrieval.models import SearchFeedback
from tests.integration.retrieval.test_search_page import login

pytestmark = pytest.mark.django_db

HTMX = {"HX-Request": "true"}
QUERY = "politica de vacaciones"


@pytest.fixture
def corpus(loaded_corpus: tuple[Corpus, LoadReport]) -> Corpus:
    return loaded_corpus[0]


def user(key: str) -> UUID:
    return User.objects.get(email=f"{key}@evaluacion.test").id


def test_a_vote_is_one_example_without_the_question(corpus: Corpus) -> None:
    lucia = user("lucia")
    result = search(lucia, QUERY)
    ticket = vote_ticket(lucia, result)
    with acting_as(lucia):
        assert not SearchFeedback.objects.exists()  # buscar no guarda nada
    vote(lucia, ticket, helpful=True)
    vote(lucia, ticket, helpful=False)  # cambia de opinión: sigue siendo uno
    with acting_as(lucia):
        [saved] = SearchFeedback.objects.all()
        with connection.cursor() as cursor:
            cursor.execute("SELECT f::text FROM search_feedback f")
            assert "vacaciones" not in cursor.fetchone()[0]
    assert not saved.helpful
    assert result.signals is not None
    assert saved.signals == pytest.approx(result.signals.as_dict())
    assert set(ABSTENTION_FEATURES) <= set(saved.signals)
    assert saved.embedding_model == result.embedding_model


def test_a_ticket_is_personal_signed_and_expires(
    corpus: Corpus, monkeypatch: pytest.MonkeyPatch
) -> None:
    lucia, carmen = user("lucia"), user("carmen")
    ticket = vote_ticket(lucia, search(lucia, QUERY))
    for who, signed in ((carmen, ticket), (lucia, ticket[:-2]), (lucia, "nada")):
        with pytest.raises(VoteExpiredError):
            vote(who, signed, helpful=True)
    monkeypatch.setattr(feedback, "VALID_FOR", timedelta(seconds=-1))
    with pytest.raises(VoteExpiredError):
        vote(lucia, ticket, helpful=True)
    assert vote_ticket(lucia, SearchResult(())) == ""


def test_the_database_keeps_each_vote_private(corpus: Corpus) -> None:
    lucia, carmen = user("lucia"), user("carmen")
    vote(lucia, vote_ticket(lucia, search(lucia, QUERY)), helpful=True)
    with acting_as(carmen):
        assert not SearchFeedback.objects.exists()
        with pytest.raises(DatabaseError), transaction.atomic():
            SearchFeedback.objects.create(
                user_id=lucia, helpful=True, embedding_model="x/y", signals={}
            )
    assert not SearchFeedback.objects.exists()


def fields(page: str) -> dict[str, str]:
    return dict(re.findall(r'type="hidden" name="(busqueda|volver)" value="([^"]+)"', page))


def test_vote_on_the_page(corpus: Corpus) -> None:
    client = login("lucia")
    page = client.get("/buscar/", {"q": QUERY}).content.decode()
    assert "¿Te sirvieron estos resultados?" in page
    sent = {**fields(page), "sirvio": "si"}
    partial = client.post("/buscar/voto/", sent, headers=HTMX).content.decode()
    assert "<html" not in partial
    assert "Gracias" in partial
    assert partial.count('aria-pressed="true"') == 1
    assert fields(partial) == fields(page)
    plain = client.post("/buscar/voto/", sent, follow=True)
    assert plain.redirect_chain == [("/buscar/?q=politica+de+vacaciones", 302)]
    assert "Gracias" in plain.content.decode()


def test_bad_votes_on_the_page(corpus: Corpus) -> None:
    client = login("lucia")
    bad = {"busqueda": "nada", "sirvio": "no", "volver": "q=vacaciones&next=https://otro.test"}
    partial = client.post("/buscar/voto/", bad, headers=HTMX)
    assert partial.status_code == 200
    assert VoteExpiredError.title in partial.content.decode()
    plain = client.post("/buscar/voto/", bad)
    assert plain["Location"] == "/buscar/?q=vacaciones"
    assert client.post("/buscar/voto/", {"sirvio": "no"}).status_code == 400
    with acting_as(user("lucia")):
        assert not SearchFeedback.objects.exists()


def test_nothing_to_rate_without_results(corpus: Corpus) -> None:
    assert "¿Te sirvieron" not in login("lucia").get("/buscar/").content.decode()
