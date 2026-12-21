"""Panel de uso: quién lo ve, qué cuenta y que nunca muestra contenido (ADR 0027)."""

from datetime import timedelta

import pytest
from django.db import DatabaseError, IntegrityError, transaction
from django.test import Client
from django.utils import timezone

from motor_rag.ai.api import Purpose, Usage, call_ledger, day_start
from motor_rag.ai.models import AICall
from motor_rag.chat import api
from motor_rag.evaluation.application.load import LoadReport
from motor_rag.evaluation.infrastructure.files import Corpus
from motor_rag.identity.models import User
from motor_rag.ingestion.infrastructure.worker_role import as_worker
from tests.integration.chat.support import user_id
from tests.integration.library.support import PASSWORD

pytestmark = pytest.mark.django_db
QUESTION = "¿Cuál es el máximo de un gasto pagado con caja chica?"
BGE = "@cf/baai/bge-m3"
GPT = "@cf/openai/gpt-oss-20b"


def logged(email: str, role: str) -> Client:
    User.objects.create_user(email, "Persona", PASSWORD, platform_role=role)
    client = Client()
    client.post("/entrar/", {"email": email, "password": PASSWORD})
    return client


@pytest.fixture
def corpus(loaded_corpus: tuple[Corpus, LoadReport]) -> Corpus:
    return loaded_corpus[0]


def spent(purpose: Purpose, model: str, neurons: float, *, person: bool = True) -> AICall:
    who = User.objects.filter(platform_role="member").values_list("id", flat=True).first()
    return AICall.objects.create(
        user_id=who if person else None,
        purpose=purpose,
        model=model,
        reserved=neurons,
        neurons=neurons,
        input_tokens=100,
        output_tokens=0,
    )


def test_only_admins_see_usage() -> None:
    member = logged("ana@empresa.mx", "member")
    auditor = logged("auditora@empresa.mx", "auditor")
    admin = logged("jefa@empresa.mx", "admin")
    assert member.get("/gestion/uso/").status_code == 404
    assert auditor.get("/gestion/uso/").status_code == 404
    page = admin.get("/gestion/uso/")
    assert page.status_code == 200
    assert 'href="/gestion/uso/"' in page.content.decode()
    assert 'href="/gestion/uso/"' not in auditor.get("/gestion/bitacora/").content.decode()
    assert "Todavía no hay uso" in page.content.decode()


def test_shows_numbers_and_never_the_questions(corpus: Corpus) -> None:
    carmen, lucia = user_id("carmen"), user_id("lucia")
    api.ask(carmen, QUESTION)
    api.ask(carmen, "¿Y en viajes al extranjero?")
    api.ask(lucia, QUESTION)
    spent(Purpose.INGESTION, BGE, 1234.5, person=False)
    spent(Purpose.ANSWER, GPT, 28.25)
    old = spent(Purpose.ANSWER, GPT, 500.0)
    AICall.objects.filter(id=old.id).update(created_at=timezone.now() - timedelta(days=40))
    admin = logged("jefa@empresa.mx", "admin")

    page = admin.get("/gestion/uso/").content.decode()
    assert "3 preguntas en 30 días" in page
    assert "1,262.8 en 30 días" in page  # el gasto de hace 40 días no entra
    assert "Procesar documentos" in page
    assert "bge-m3" in page
    assert "gpt-oss-20b" in page
    assert "caja chica" not in page
    assert "carmen" not in page.casefold()

    longer = admin.get("/gestion/uso/?dias=90").content.decode()
    assert "1,762.8 en 90 días" in longer


def test_the_database_counts_only_for_admins(corpus: Corpus) -> None:
    carmen = user_id("carmen")
    api.ask(carmen, QUESTION)
    since = day_start(timezone.now())
    # Aunque alguien llame la función sin pasar por la aplicación, sin ser admin no hay nada.
    assert api.questions_by_day(carmen, since) == []
    admin = User.objects.create_user("jefa@empresa.mx", "Jefa", PASSWORD, platform_role="admin")
    [today] = api.questions_by_day(admin.id, since)
    assert (today.day, today.questions, today.people) == (since.date(), 1, 1)
    admin.is_active = False
    admin.save()
    assert api.questions_by_day(admin.id, since) == []


def test_each_vector_call_is_recorded_with_its_person(corpus: Corpus) -> None:
    # Al cargar el corpus, el worker anotó los fragmentos sin persona.
    assert AICall.objects.filter(purpose="ingestion.chunks", user_id__isnull=True).exists()
    carmen = user_id("carmen")
    api.ask(carmen, QUESTION)
    calls = AICall.objects.filter(user_id=carmen)
    assert set(calls.values_list("purpose", flat=True)) == {"search.query", "chat.sentences"}
    assert all(c.neurons == 0 and (c.input_tokens or 0) > 0 for c in calls)


def test_vectors_count_against_the_daily_limit(corpus: Corpus) -> None:
    carmen = user_id("carmen")
    assert api.writing_quota(carmen).left > 0
    spent(Purpose.INGESTION, BGE, 8_000.0, person=False)
    assert api.writing_quota(carmen).left == 0


def test_only_unattended_work_has_no_person() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        spent(Purpose.SEARCH, BGE, 1.0, person=False)
    spent(Purpose.EVALUATION, BGE, 1.0, person=False)


def test_the_worker_can_record_but_not_read() -> None:
    with as_worker():
        call_ledger().record(None, Purpose.INGESTION, BGE, Usage(input_tokens=10, neurons=0.5))
        with pytest.raises(DatabaseError), transaction.atomic():
            AICall.objects.count()
    assert AICall.objects.get(input_tokens=10, neurons=0.5).purpose == "ingestion.chunks"
