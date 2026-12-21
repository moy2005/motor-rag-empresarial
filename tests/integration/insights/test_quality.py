"""Panel de calidad: quién lo ve, qué cuenta y que nunca muestra contenido (ADR 0028)."""

from uuid import UUID

import pytest
from django.utils import timezone

from motor_rag.access.api import acting_as, ensure_department
from motor_rag.ai.api import day_start
from motor_rag.chat import api
from motor_rag.chat.api import Answer, Mode, Reason, Status
from motor_rag.evaluation.application.load import LoadReport
from motor_rag.evaluation.infrastructure.files import Corpus
from motor_rag.identity.models import User
from motor_rag.retrieval.api import search_votes_by_day
from motor_rag.retrieval.models import SearchFeedback
from tests.integration.chat.support import user_id
from tests.integration.insights.test_usage import logged
from tests.integration.library.support import PASSWORD

pytestmark = pytest.mark.django_db
FOUND = "¿Cuál es el máximo de un gasto pagado con caja chica?"
NOWHERE = "¿Cuántos tornillos lleva el satélite de la empresa?"
SECRET_COMMENT = "Mi jefe me debe tres quincenas"


@pytest.fixture
def corpus(loaded_corpus: tuple[Corpus, LoadReport]) -> Corpus:
    return loaded_corpus[0]


def answer_of(who: UUID, question: str, *, nowhere: bool = False) -> Answer:
    """Con `nowhere`, se busca en un departamento sin documentos: no hay respuesta."""
    places = frozenset({ensure_department("Sin documentos", "sin-documentos")[0]})
    result = api.ask(who, question, department_ids=places if nowhere else frozenset())
    assert result.exchange.answer is not None
    return result.exchange.answer


def test_only_admins_see_quality() -> None:
    member = logged("ana@empresa.mx", "member")
    auditor = logged("auditora@empresa.mx", "auditor")
    admin = logged("jefa@empresa.mx", "admin")
    assert member.get("/gestion/calidad/").status_code == 404
    assert auditor.get("/gestion/calidad/").status_code == 404
    page = admin.get("/gestion/calidad/").content.decode()
    assert 'href="/gestion/calidad/"' in page
    assert "Todavía no hay preguntas ni votos" in page


def test_counts_without_showing_questions_or_comments(corpus: Corpus) -> None:
    carmen, lucia = user_id("carmen"), user_id("lucia")
    found, also_found = answer_of(carmen, FOUND), answer_of(lucia, FOUND)
    nowhere = answer_of(lucia, NOWHERE, nowhere=True)
    assert (found.status, nowhere.status) == (Status.ANSWERED, Status.NO_EVIDENCE)
    api.rate(carmen, found.id, helpful=True)
    api.rate(lucia, also_found.id, helpful=False, comment=SECRET_COMMENT)
    with acting_as(lucia):
        SearchFeedback.objects.create(
            user_id=lucia, helpful=False, embedding_model="x/y", signals={}
        )
    admin = logged("jefa@empresa.mx", "admin")

    page = admin.get("/gestion/calidad/").content.decode()
    assert "1 de 3 (33 %) en 30 días" in page
    assert "1 voto trae comentario" in page
    assert "Otra cosa" in page  # un comentario sin motivo cuenta como «otra cosa»
    for content in (SECRET_COMMENT, "caja chica", "tornillos", "carmen", "lucia"):
        assert content.casefold() not in page.casefold()


def test_the_database_counts_only_for_admins(corpus: Corpus) -> None:
    carmen = user_id("carmen")
    answer = answer_of(carmen, FOUND)
    api.rate(carmen, answer.id, helpful=False, reason=Reason.WRONG)
    with acting_as(carmen):
        SearchFeedback.objects.create(
            user_id=carmen, helpful=True, embedding_model="x/y", signals={}
        )
    since = day_start(timezone.now())
    # Aunque alguien llame las funciones sin pasar por la aplicación, sin ser admin no hay nada.
    assert api.answers_by_day(carmen, since) == []
    assert api.votes_by_day(carmen, since) == []
    assert search_votes_by_day(carmen, since) == []
    admin = User.objects.create_user("jefa@empresa.mx", "Jefa", PASSWORD, platform_role="admin")
    [answers] = api.answers_by_day(admin.id, since)
    assert (answers.mode, answers.status, answers.answers) == (Mode.EXTRACTIVE, Status.ANSWERED, 1)
    [vote] = api.votes_by_day(admin.id, since)
    assert (vote.helpful, vote.reason, vote.votes, vote.commented) == (False, Reason.WRONG, 1, 0)
    [search_vote] = search_votes_by_day(admin.id, since)
    assert (search_vote.helpful, search_vote.votes) == (True, 1)
