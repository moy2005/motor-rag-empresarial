"""Panel de operación: quién lo ve, qué cuenta, el reintento y que nunca muestra documentos
(ADR 0029)."""

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from celery import current_app
from django.test import Client
from django.utils import timezone
from pytest_django.fixtures import Settings

from motor_rag.access.models import Department
from motor_rag.ai.api import AIQuotaExceededError, FakeEmbeddings
from motor_rag.audit.models import AuditEvent
from motor_rag.identity.models import User
from motor_rag.ingestion import api
from motor_rag.ingestion.domain.jobs import ErrorCode, Stage
from motor_rag.ingestion.infrastructure import wiring
from motor_rag.ingestion.infrastructure.wiring import jobs, pipeline
from motor_rag.ingestion.infrastructure.worker_role import as_worker
from motor_rag.ingestion.interface import tasks
from motor_rag.ingestion.models import IngestionJob
from motor_rag.library.models import Document, DocumentVersion
from tests.fixtures.pdfs import text_pdf
from tests.integration.insights.test_usage import logged as logged_with_role
from tests.integration.library.support import all_documents, logged, person, send

pytestmark = pytest.mark.django_db

POLICY = [["Politica de viajes", "Los viaticos se comprueban en 10 dias habiles."]]
TITLE = "Viajes confidenciales"


@pytest.fixture(autouse=True)
def storage_dir(settings: Settings, tmp_path: Path) -> None:
    settings.LIBRARY_STORAGE_DIR = tmp_path / "archivos"
    settings.LIBRARY_MAX_UPLOAD_BYTES = 1024 * 1024
    settings.INGESTION_DISPATCHER = "manual"


@pytest.fixture
def legal() -> Department:
    return Department.objects.create(name="Legal", slug="legal")


@pytest.fixture
def editor(legal: Department) -> Client:
    person("eva@empresa.mx", legal, "editor")
    return logged("eva@empresa.mx")


@pytest.fixture
def admin() -> Client:
    return logged_with_role("ada@empresa.mx", "admin")


def admin_id() -> Any:
    return User.objects.get(email="ada@empresa.mx").id


def worker_rows(model: Any, **filters: Any) -> list[Any]:
    with as_worker():
        return list(model.objects.filter(**filters))


def latest_job() -> IngestionJob:
    job = sorted(worker_rows(IngestionJob), key=lambda j: j.created_at)[-1]
    assert isinstance(job, IngestionJob)
    return job


def statuses() -> list[str]:
    return sorted(v.status for v in worker_rows(DocumentVersion))


class Exhausted(FakeEmbeddings):
    def embed(self, texts: list[str]) -> list[list[float]]:
        raise AIQuotaExceededError(str(len(texts)))


def upload_failing(editor: Client, legal: Department, monkeypatch: pytest.MonkeyPatch) -> None:
    """Sube un documento y su versión falla porque se agotó la cuota de IA."""
    send(editor, legal, text_pdf(POLICY), title=TITLE)
    monkeypatch.setattr(wiring, "embedding_provider", lambda *_, **__: Exhausted())
    assert pipeline().run(latest_job().id) is Stage.FAILED
    monkeypatch.setattr(wiring, "embedding_provider", lambda *_, **__: FakeEmbeddings())


@pytest.fixture
def failed(editor: Client, legal: Department, monkeypatch: pytest.MonkeyPatch) -> Document:
    upload_failing(editor, legal, monkeypatch)
    [document] = all_documents()
    return document


class TestWhoSees:
    def test_only_admins_see_the_page(self, editor: Client) -> None:
        assert editor.get("/gestion/operacion/").status_code == 404
        auditor = logged_with_role("aldo@empresa.mx", "auditor")
        assert auditor.get("/gestion/operacion/").status_code == 404
        assert "/gestion/operacion/" not in auditor.get("/gestion/bitacora/").content.decode()

    def test_admins_find_it_in_the_menu(self, admin: Client) -> None:
        page = admin.get("/gestion/operacion/").content.decode()
        assert 'href="/gestion/operacion/" aria-current="page"' in page
        assert "Operación" in page

    def test_the_database_answers_nothing_to_others(self, failed: Document) -> None:
        eva = User.objects.get(email="eva@empresa.mx").id
        since = timezone.now() - timedelta(days=1)
        assert api.failures(eva, since) == []
        assert api.open_jobs(eva) == []


class TestCounts:
    def test_open_jobs_by_stage(self, admin: Client, editor: Client, legal: Department) -> None:
        send(editor, legal, text_pdf(POLICY), title=TITLE)
        [row] = api.open_jobs(admin_id())
        assert (row.stage, row.jobs, row.stalled) == (Stage.QUEUED, 1, 0)
        page = admin.get("/gestion/operacion/").content.decode()
        assert "1 trabajo abierto" in page
        assert "En cola" in page
        assert TITLE not in page
        assert "Contrato.pdf" not in page

    def test_stalled_jobs_are_counted(
        self, admin: Client, editor: Client, legal: Department
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        job = latest_job()
        long_ago = timezone.now() - timedelta(hours=1)
        with as_worker():
            jobs.claim(job.id, long_ago, long_ago + timedelta(minutes=20))
        [row] = api.open_jobs(admin_id())
        assert (row.stage, row.stalled) == (Stage.VALIDATING, 1)
        assert "1 trabajo detenido" in admin.get("/gestion/operacion/").content.decode()

    def test_failures_by_cause_without_the_document(self, admin: Client, failed: Document) -> None:
        [row] = api.failures(admin_id(), timezone.now() - timedelta(days=1))
        assert (row.code, row.failed, row.unresolved) == (ErrorCode.AI_QUOTA, 1, 1)
        page = admin.get("/gestion/operacion/").content.decode()
        assert "Se agotó la cuota diaria de la IA" in page
        assert "Reintentar 1" in page
        assert TITLE not in page
        assert "Legal" not in page
        assert "eva@empresa.mx" not in page

    def test_an_old_failure_is_still_pending(self, admin: Client, failed: Document) -> None:
        with as_worker():
            IngestionJob.objects.update(finished_at=timezone.now() - timedelta(days=200))
        [row] = api.failures(admin_id(), timezone.now() - timedelta(days=7))
        assert (row.failed, row.unresolved) == (0, 1)

    def test_archived_documents_are_not_pending(
        self, admin: Client, failed: Document, legal: Department
    ) -> None:
        person("mario@empresa.mx", legal, "manager")
        logged("mario@empresa.mx").post(f"/biblioteca/{failed.id}/archivar/")
        [row] = api.failures(admin_id(), timezone.now() - timedelta(days=1))
        assert (row.failed, row.unresolved) == (1, 0)
        assert "Reintentar 1" not in admin.get("/gestion/operacion/").content.decode()

    def test_a_retried_version_is_not_pending(self, admin: Client, failed: Document) -> None:
        logged("eva@empresa.mx").post(f"/biblioteca/{failed.id}/versiones/1/reintentar/")
        [row] = api.failures(admin_id(), timezone.now() - timedelta(days=1))
        assert row.unresolved == 0

    def test_without_a_broker_the_queue_is_unknown(self, admin: Client) -> None:
        assert api.queue_status() == api.QueueStatus(None, None)
        assert "No se pudo preguntar a la cola" in admin.get("/gestion/operacion/").content.decode()


class TestRetry:
    def test_admin_retries_every_pending_version(
        self,
        admin: Client,
        editor: Client,
        legal: Department,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        upload_failing(editor, legal, monkeypatch)
        upload_failing(editor, legal, monkeypatch)
        assert statuses() == ["failed", "failed"]
        response = admin.post("/gestion/operacion/reintentar/", {"causa": "ai_quota"}, follow=True)
        assert "Se van a procesar otra vez 2 versiones" in response.content.decode()
        assert statuses() == ["processing", "processing"]
        queued = worker_rows(IngestionJob, stage=Stage.QUEUED)
        assert len(queued) == 2
        assert {job.requested_by_id for job in queued} == {admin_id()}
        for job in queued:
            assert pipeline().run(job.id) is Stage.INDEXED
        assert statuses() == ["ready", "ready"]
        event = AuditEvent.objects.get(action="ingestion.retry_requested")
        assert event.actor_id == admin_id()
        assert (event.object_type, event.object_id) == ("ingestion_error", "ai_quota")
        assert event.metadata == {"versions": 2}

    def test_files_that_failed_on_their_own_are_not_retried(
        self, admin: Client, failed: Document
    ) -> None:
        with as_worker():
            IngestionJob.objects.update(error_code=ErrorCode.UNREADABLE_PDF.value)
        page = admin.get("/gestion/operacion/").content.decode()
        assert "Hay que subir el archivo de nuevo" in page
        response = admin.post("/gestion/operacion/reintentar/", {"causa": "unreadable_pdf"})
        assert response.status_code == 302
        assert statuses() == ["failed"]
        assert not AuditEvent.objects.filter(action="ingestion.retry_requested").exists()

    def test_nothing_pending_means_nothing_to_do(self, admin: Client) -> None:
        for cause in ("ai_quota", "no-existe", ""):
            response = admin.post("/gestion/operacion/reintentar/", {"causa": cause}, follow=True)
            assert "Ya no hay versiones pendientes" in response.content.decode()
        assert not AuditEvent.objects.filter(action="ingestion.retry_requested").exists()

    def test_others_cannot_retry(self, failed: Document, editor: Client) -> None:
        response = editor.post("/gestion/operacion/reintentar/", {"causa": "ai_quota"})
        assert response.status_code == 404
        assert statuses() == ["failed"]
        assert admin_get_is_post_only()

    def test_with_celery_the_worker_does_it_after_commit(
        self,
        admin: Client,
        failed: Document,
        settings: Settings,
        monkeypatch: pytest.MonkeyPatch,
        django_capture_on_commit_callbacks: Any,
    ) -> None:
        sent: list[tuple[str, list[str]]] = []
        monkeypatch.setattr(
            current_app, "send_task", lambda name, args, **_: sent.append((name, args))
        )
        settings.INGESTION_DISPATCHER = "celery"
        with django_capture_on_commit_callbacks(execute=True):
            admin.post("/gestion/operacion/reintentar/", {"causa": "ai_quota"})
        assert sent == [("ingestion.retry_failed", ["ai_quota", str(admin_id())])]
        assert statuses() == ["failed"]
        settings.INGESTION_DISPATCHER = "manual"
        assert tasks.retry_failed(*sent[0][1]) == 1
        assert statuses() == ["processing"]

    def test_without_the_queue_it_says_so(
        self, admin: Client, failed: Document, settings: Settings
    ) -> None:
        settings.CELERY_BROKER_URL = "redis://127.0.0.1:1/0"
        page = admin.post("/gestion/operacion/reintentar/", {"causa": "ai_quota"}, follow=True)
        assert "El servicio de tareas no responde" in page.content.decode()
        assert not AuditEvent.objects.filter(action="ingestion.retry_requested").exists()


def admin_get_is_post_only() -> bool:
    client = logged_with_role("alba@empresa.mx", "admin")
    return client.get("/gestion/operacion/reintentar/").status_code == 405
