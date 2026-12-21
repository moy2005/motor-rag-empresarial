"""Cambiar de modelo de vectores sin detener la búsqueda (ADR 0032)."""

from typing import Any

import pytest
from django.db import connection

from motor_rag.access.api import acting_as
from motor_rag.ai.api import FAKE, FAKE_ALT
from motor_rag.audit.models import AuditEvent
from motor_rag.evaluation.application.load import LoadReport
from motor_rag.evaluation.infrastructure.files import Corpus
from motor_rag.identity.models import User
from motor_rag.ingestion import api as ingestion
from motor_rag.ingestion.infrastructure.embedding_models import coverage
from motor_rag.ingestion.infrastructure.models import ChunkEmbedding, EmbeddingModel
from motor_rag.ingestion.infrastructure.wiring import refill_now
from motor_rag.retrieval import api as retrieval
from motor_rag.shared.infrastructure.worker_role import as_worker
from tests.integration.chat.support import user_id
from tests.integration.insights.test_usage import logged

pytestmark = pytest.mark.django_db
QUESTION = "¿Cuál es el máximo de un gasto pagado con caja chica?"


@pytest.fixture
def corpus(loaded_corpus: tuple[Corpus, LoadReport]) -> Corpus:
    return loaded_corpus[0]


def admin_id() -> Any:
    return User.objects.get(email="ada@empresa.mx").id


def ready() -> None:
    """El worker corre seguido; aquí, hasta que no falte nada."""
    while refill_now():
        pass


def found(text: str = QUESTION) -> retrieval.SearchResult:
    return retrieval.search(user_id("carmen"), text)


class TestSwitch:
    def test_prepare_then_switch_without_stopping(self, corpus: Corpus) -> None:
        admin = logged("ada@empresa.mx", "admin")
        page = admin.get("/gestion/operacion/").content.decode()
        assert "La búsqueda por significado usa <strong>palabras-1024</strong>" in page
        assert '<option value="palabras-1024-b">' in page

        response = admin.post("/gestion/operacion/modelo/", {"modelo": "palabras-1024-b"})
        assert response.status_code == 302
        # Mientras se prepara, se sigue buscando con el de hoy.
        before = found()
        assert before.embedding_model == "fake/palabras-1024"
        assert before.signals is not None
        assert before.signals.semantic

        ready()
        page = admin.get("/gestion/operacion/").content.decode()
        assert "palabras-1024-b está listo" in page
        assert "Buscar con palabras-1024-b" in page

        page = admin.post("/gestion/operacion/modelo/cambiar/", follow=True).content.decode()
        assert "Desde ahora la búsqueda usa palabras-1024-b" in page
        after = found()
        assert after.embedding_model == "fake/palabras-1024-b"
        assert after.signals is not None
        assert after.signals.semantic
        assert after.passages
        assert retrieval.search_embedding_model() == "fake/palabras-1024-b"
        assert ingestion.active_embedding_model() == FAKE_ALT

        actions = sorted(
            AuditEvent.objects.filter(action__startswith="ingestion.embedding").values_list(
                "action", "object_id", "metadata"
            )
        )
        assert actions == [
            ("ingestion.embedding_candidate_chosen", "fake/palabras-1024-b", {}),
            (
                "ingestion.embedding_model_switched",
                "fake/palabras-1024-b",
                {"before": "fake/palabras-1024"},
            ),
        ]

    def test_it_does_not_switch_until_every_vector_is_there(self, corpus: Corpus) -> None:
        admin = logged("ada@empresa.mx", "admin")
        admin.post("/gestion/operacion/modelo/", {"modelo": "palabras-1024-b"})
        ready()
        # Un fragmento sin vector, como una versión publicada a medio relleno.
        with as_worker():
            ChunkEmbedding.objects.filter(embedding_model__name=FAKE_ALT.name)[:1].get().delete()
        page = admin.get("/gestion/operacion/").content.decode()
        assert "Preparando <strong>palabras-1024-b</strong>" in page
        page = admin.post("/gestion/operacion/modelo/cambiar/", follow=True).content.decode()
        assert "Todavía le faltan vectores" in page
        assert ingestion.active_embedding_model() == FAKE

    def test_going_back_reuses_the_vectors_already_there(self, corpus: Corpus) -> None:
        admin = logged("ada@empresa.mx", "admin")
        admin.post("/gestion/operacion/modelo/", {"modelo": "palabras-1024-b"})
        ready()
        admin.post("/gestion/operacion/modelo/cambiar/")
        admin.post("/gestion/operacion/modelo/", {"modelo": "palabras-1024"})
        # El anterior conserva sus vectores: está listo sin gastar.
        assert refill_now() == 0
        with acting_as(admin_id()):
            assert coverage(FAKE).complete
        admin.post("/gestion/operacion/modelo/cambiar/")
        assert ingestion.active_embedding_model() == FAKE

    def test_stop_preparing(self, corpus: Corpus) -> None:
        admin = logged("ada@empresa.mx", "admin")
        admin.post("/gestion/operacion/modelo/", {"modelo": "palabras-1024-b"})
        page = admin.post(
            "/gestion/operacion/modelo/", {"accion": "dejar"}, follow=True
        ).content.decode()
        assert "Se dejó de preparar" in page
        assert ingestion.candidate_embedding_model() is None
        assert AuditEvent.objects.filter(action="ingestion.embedding_candidate_dropped").exists()

    def test_the_active_model_cannot_be_prepared(self, corpus: Corpus) -> None:
        admin = logged("ada@empresa.mx", "admin")
        assert (
            admin.post("/gestion/operacion/modelo/", {"modelo": "palabras-1024"}).status_code == 404
        )
        assert admin.post("/gestion/operacion/modelo/", {"modelo": "otro"}).status_code == 404
        assert not EmbeddingModel.objects.filter(is_candidate=True).exists()


class TestOnlyAdmins:
    @pytest.mark.parametrize("role", ["auditor", "member"])
    def test_others_cannot_see_or_change_it(self, corpus: Corpus, role: str) -> None:
        other = logged("otra@empresa.mx", role)
        assert other.get("/gestion/operacion/").status_code == 404
        assert (
            other.post("/gestion/operacion/modelo/", {"modelo": "palabras-1024-b"}).status_code
            == 404
        )
        assert other.post("/gestion/operacion/modelo/cambiar/").status_code == 404
        assert ingestion.candidate_embedding_model() is None

    def test_the_function_never_reads_a_vector(self) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT has_column_privilege('motor_search', 'chunk_embedding', 'chunk_id',"
                " 'SELECT'), has_column_privilege('motor_search', 'chunk_embedding',"
                " 'embedding', 'SELECT')"
            )
            assert cursor.fetchone() == (True, False)

    def test_the_coverage_function_answers_nothing_to_others(self, corpus: Corpus) -> None:
        with acting_as(user_id("carmen")), connection.cursor() as cursor:
            cursor.execute("SELECT done, total FROM ingestion_embedding_coverage(NULL)")
            assert cursor.fetchone() == (0, 0)


def test_the_worker_fills_what_was_published_during_the_switch(corpus: Corpus) -> None:
    """Una versión que el worker vectorizó con el anterior justo al cambiar."""
    with as_worker():
        missing = ChunkEmbedding.objects.filter(embedding_model__name=FAKE.name)[:1].get()
        chunk = missing.chunk_id
        missing.delete()
    assert refill_now() == 1
    with as_worker():
        assert ChunkEmbedding.objects.filter(
            chunk_id=chunk, embedding_model__name=FAKE.name
        ).exists()
