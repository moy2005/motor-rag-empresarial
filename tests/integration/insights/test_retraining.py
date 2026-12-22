"""Reentrenar la neurona con los votos: quién lo pide, qué lee y cuándo reemplaza a la actual
(ADR 0031)."""

from typing import Any
from uuid import UUID

import pytest
from celery import current_app
from django.db import connection
from django.utils import timezone
from pytest_django.fixtures import Settings

from motor_rag.access.api import acting_as
from motor_rag.audit.models import AuditEvent
from motor_rag.chat import api as chat
from motor_rag.chat.api import Reason
from motor_rag.evaluation.application.load import LoadReport
from motor_rag.evaluation.infrastructure.files import Corpus
from motor_rag.identity.models import User
from motor_rag.insights.application.retraining import MIN_VOTES, retrain
from motor_rag.retrieval import api
from motor_rag.retrieval.models import AbstentionTraining, SearchFeedback
from motor_rag.shared.infrastructure.worker_role import as_worker
from tests.integration.chat.support import user_id
from tests.integration.insights.test_usage import logged

pytestmark = pytest.mark.django_db
QUESTION = "¿Cuál es el máximo de un gasto pagado con caja chica?"


def signals(top: float, gap: float = 0.05) -> dict[str, Any]:
    return {"semantic": True, "semantic_top": top, "semantic_gap": gap, "lexical_top": top}


def votes(answered: int, unanswered: int) -> None:
    """Votos de búsqueda: los que sirvieron tienen pasajes muy parecidos; los demás, no."""
    who = User.objects.create_user("vota@empresa.mx", "Vota", "Prueba-larga-2026!")
    model = api.search_embedding_model()
    with acting_as(who.id):
        _votes(who, model, answered, unanswered)


def _votes(who: User, model: str, answered: int, unanswered: int) -> None:
    for i in range(answered):
        SearchFeedback.objects.create(
            user=who, helpful=True, embedding_model=model, signals=signals(0.8 + i / 1000)
        )
    for i in range(unanswered):
        SearchFeedback.objects.create(
            user=who, helpful=False, embedding_model=model, signals=signals(0.2 + i / 1000)
        )


def started() -> UUID:
    admin = User.objects.filter(platform_role="admin").first() or User.objects.create_user(
        "ada@empresa.mx", "Ada", "Prueba-larga-2026!", platform_role="admin"
    )
    training_id = api.start_training(admin.id, api.search_embedding_model(), timezone.now())
    assert training_id is not None
    return training_id


def run(training_id: UUID) -> str:
    return retrain(training_id, timezone.now, worker=as_worker)


def row(training_id: UUID) -> AbstentionTraining:
    return AbstentionTraining.objects.get(id=training_id)


class TestRetrain:
    def test_a_better_neuron_replaces_none(self) -> None:
        votes(answered=8, unanswered=8)
        training_id = started()
        assert run(training_id) == "activated"
        done = row(training_id)
        assert (done.vote_examples, done.baseline_examples) == (16, 0)
        assert done.validation is not None
        assert done.validation["auc"] > 0.5
        assert done.current_auc is None
        assert done.finished_at is not None
        model = api.abstention_model()
        assert model is not None
        assert model.embedding_model == api.search_embedding_model()
        assert model.probability(signals(0.2)) > model.probability(signals(0.85))

    def test_it_stays_when_it_does_not_improve(self) -> None:
        votes(answered=8, unanswered=8)
        first = started()
        assert run(first) == "activated"
        second = started()
        assert run(second) == "kept"
        assert row(second).current_auc == pytest.approx(1.0)
        assert row(second).weights is not None
        # La búsqueda sigue con la primera.
        assert api.abstention_model() == api.AbstentionModel.from_dict(row(first).weights or {})

    def test_too_few_votes(self) -> None:
        votes(answered=MIN_VOTES // 2, unanswered=MIN_VOTES // 2 - 1)
        training_id = started()
        assert run(training_id) == "not_enough"
        assert row(training_id).weights is None
        assert api.trained_since() is None

    def test_one_at_a_time(self) -> None:
        started()
        admin = User.objects.get(email="ada@empresa.mx")
        assert api.start_training(admin.id, "x/y", timezone.now()) is None

    def test_baseline_examples_only_with_their_model(self) -> None:
        assert len(api.baseline_examples("cloudflare/@cf/baai/bge-m3")) == 100
        assert api.baseline_examples(api.search_embedding_model()) == []


class TestChatVotes:
    def test_only_votes_that_say_whether_there_was_an_answer(
        self, loaded_corpus: tuple[Corpus, LoadReport]
    ) -> None:
        carmen = user_id("carmen")
        model = api.search_embedding_model()
        for helpful, reason in (
            (True, None),
            (False, Reason.OFF_TOPIC),
            (False, Reason.INCOMPLETE),
            (False, Reason.WRONG),
        ):
            answer = chat.ask(carmen, QUESTION).exchange.answer
            assert answer is not None
            chat.rate(carmen, answer.id, helpful=helpful, reason=reason, comment="privado")
        with as_worker():
            labels = [label for _, label in chat.vote_examples(model, 50)]
        assert sorted(labels) == [False, True]

    def test_the_worker_never_reads_comments(self) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT has_column_privilege('motor_worker', 'feedback', 'comment', 'SELECT'),"
                " has_column_privilege('motor_worker', 'search_feedback', 'user_id', 'SELECT'),"
                " has_column_privilege('motor_worker', 'feedback', 'helpful', 'SELECT')"
            )
            assert cursor.fetchone() == (False, False, True)


class TestScreen:
    def test_admin_asks_and_the_worker_answers(
        self, django_capture_on_commit_callbacks: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            current_app, "send_task", lambda name, args, **_: current_app.tasks[name](*args)
        )
        votes(answered=8, unanswered=8)
        admin = logged("ada@empresa.mx", "admin")
        page = admin.get("/gestion/calidad/").content.decode()
        assert "Reentrenar con los votos" in page
        assert "Hoy usa la que se entrenó con las 100 preguntas" in page
        # El worker empieza cuando se confirma la petición; la página se lee después.
        with django_capture_on_commit_callbacks(execute=True):
            response = admin.post("/gestion/calidad/neurona/")
        assert response["Location"] == "/gestion/calidad/"
        page = admin.get("/gestion/calidad/").content.decode()
        assert "Empezó el reentrenamiento" in page
        assert "Mejoró: ya la usa la búsqueda" in page
        assert "Desde el" in page
        event = AuditEvent.objects.get(action="retrieval.abstention_retrain_requested")
        assert event.object_id == str(AbstentionTraining.objects.get().id)

    def test_a_running_one_is_not_repeated(self) -> None:
        admin = logged("ada@empresa.mx", "admin")
        started()
        response = admin.post("/gestion/calidad/neurona/", follow=True)
        page = response.content.decode()
        assert "Ya hay un reentrenamiento en curso" in page
        assert "Reentrenar con los votos" not in page
        assert AbstentionTraining.objects.count() == 1

    def test_without_the_queue_it_says_so_and_starts_nothing(self, settings: Settings) -> None:
        """Si no, quedaría «en curso» media hora sin que nadie lo hiciera (ADR 0037)."""
        settings.CELERY_BROKER_URL = "redis://127.0.0.1:1/0"
        page = logged("ada@empresa.mx", "admin").post("/gestion/calidad/neurona/", follow=True)
        assert "El servicio de tareas no responde" in page.content.decode()
        assert not AbstentionTraining.objects.exists()

    def test_others_cannot_ask(self) -> None:
        auditor = logged("aldo@empresa.mx", "auditor")
        assert auditor.post("/gestion/calidad/neurona/").status_code == 404
        assert not AbstentionTraining.objects.exists()
