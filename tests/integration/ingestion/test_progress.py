"""Cierre de la fase 5: historial por etapa, reintento de una versión que falló y avance en vivo
con sus permisos."""

from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from asgiref.sync import async_to_sync
from asgiref.testing import ApplicationCommunicator
from channels.layers import get_channel_layer
from django.test import Client
from django.utils import timezone
from pytest_django.fixtures import Settings

from config.asgi import application
from motor_rag.access.api import acting_as
from motor_rag.access.models import Department, Membership
from motor_rag.ai.api import AIQuotaExceededError, FakeEmbeddings
from motor_rag.audit.models import AuditEvent
from motor_rag.identity.models import User
from motor_rag.ingestion.domain.jobs import ErrorCode, Stage
from motor_rag.ingestion.infrastructure import wiring
from motor_rag.ingestion.infrastructure.live import group_for
from motor_rag.ingestion.infrastructure.wiring import jobs, pipeline
from motor_rag.ingestion.infrastructure.worker_role import as_worker
from motor_rag.ingestion.interface.consumers import NOT_FOUND, DocumentProgressConsumer
from motor_rag.ingestion.models import IngestionJob, IngestionStageRun
from motor_rag.library.models import Document, DocumentVersion
from tests.fixtures.pdfs import text_pdf
from tests.integration.library.support import all_documents, logged, person, send

pytestmark = pytest.mark.django_db

POLICY = [["Politica de viajes", "Los viaticos se comprueban en 10 dias habiles."]]
STEPS = ["validating", "extracting", "chunking", "embedding", "publishing"]


@pytest.fixture(autouse=True)
def storage_dir(settings: Settings, tmp_path: Path) -> Path:
    settings.LIBRARY_STORAGE_DIR = tmp_path / "archivos"
    settings.LIBRARY_MAX_UPLOAD_BYTES = 1024 * 1024
    return tmp_path / "archivos"


@pytest.fixture
def manual(settings: Settings) -> None:
    settings.INGESTION_DISPATCHER = "manual"


@pytest.fixture
def legal() -> Department:
    return Department.objects.create(name="Legal", slug="legal")


@pytest.fixture
def editor(legal: Department) -> Client:
    person("eva@empresa.mx", legal, "editor")
    return logged("eva@empresa.mx")


def worker_rows(model: Any, **filters: Any) -> list[Any]:
    with as_worker():
        return list(model.objects.filter(**filters))


def runs() -> list[tuple[str, int, str, str]]:
    rows = worker_rows(IngestionStageRun)
    return [
        (r.stage, r.attempt, r.status, r.error_code)
        for r in sorted(rows, key=lambda r: (r.attempt, STEPS.index(r.stage)))
    ]


def latest_job(**filters: Any) -> IngestionJob:
    rows = sorted(worker_rows(IngestionJob, **filters), key=lambda j: j.created_at)
    job = rows[-1]
    assert isinstance(job, IngestionJob)
    return job


def versions_of(document: Document) -> list[tuple[int, bool, str]]:
    rows = worker_rows(DocumentVersion, document=document)
    return sorted((v.version_number, v.is_active, v.status) for v in rows)


class Exhausted(FakeEmbeddings):
    def embed(self, texts: list[str]) -> list[list[float]]:
        raise AIQuotaExceededError(str(len(texts)))


@pytest.fixture
def failed(
    manual: None, editor: Client, legal: Department, monkeypatch: pytest.MonkeyPatch
) -> Document:
    """Un documento cuya única versión falló porque se agotó la cuota de IA."""
    send(editor, legal, text_pdf(POLICY), title="Viajes")
    monkeypatch.setattr(wiring, "embedding_provider", lambda *_, **__: Exhausted())
    assert pipeline().run(latest_job().id) is Stage.FAILED
    monkeypatch.setattr(wiring, "embedding_provider", lambda *_, **__: FakeEmbeddings())
    [document] = all_documents()
    return document


class TestStageRuns:
    def test_each_stage_records_its_attempt(self, editor: Client, legal: Department) -> None:
        send(editor, legal, text_pdf(POLICY))
        assert runs() == [(stage, 1, "done", "") for stage in STEPS]
        for run in worker_rows(IngestionStageRun):
            assert run.finished_at is not None
            assert run.finished_at >= run.started_at

    def test_failure_records_where_and_why(self, failed: Document) -> None:
        assert runs()[-1] == ("embedding", 1, "failed", ErrorCode.AI_QUOTA.value)
        assert [r[2] for r in runs()[:-1]] == ["done"] * 3

    def test_interrupted_attempt_stays_in_the_history(
        self, manual: None, editor: Client, legal: Department
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        job = latest_job()
        now = timezone.now()
        with as_worker():
            jobs.claim(job.id, now, now + timedelta(minutes=20))
            jobs.advance(job.id, Stage.EXTRACTING, now, now + timedelta(minutes=20))
            assert jobs.requeue_stalled(now + timedelta(minutes=21)) == [job.id]
        assert pipeline().run(job.id) is Stage.INDEXED
        first = [r for r in runs() if r[1] == 1]
        assert first == [("validating", 1, "done", ""), ("extracting", 1, "interrupted", "")]
        assert [r[0] for r in runs() if r[1] == 2] == STEPS

    def test_history_follows_the_read_rules(self, editor: Client, legal: Department) -> None:
        send(editor, legal, text_pdf(POLICY))
        reader = person("rita@empresa.mx", legal, "reader")
        sales = Department.objects.create(name="Ventas", slug="ventas")
        outsider = person("otto@empresa.mx", sales, "manager")
        with acting_as(reader.id):
            assert IngestionStageRun.objects.count() == len(STEPS)
            assert IngestionStageRun.objects.update(status="done") == 0
        with acting_as(outsider.id):
            assert IngestionStageRun.objects.count() == 0

    def test_purge_removes_the_history(
        self, editor: Client, legal: Department, django_capture_on_commit_callbacks: Any
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        [document] = all_documents()
        person("mario@empresa.mx", legal, "manager")
        manager = logged("mario@empresa.mx")
        manager.post(f"/biblioteca/{document.id}/archivar/")
        with django_capture_on_commit_callbacks(execute=True):
            manager.post(f"/biblioteca/{document.id}/eliminar/", {"confirm": "on"})
        assert worker_rows(IngestionStageRun) == []


class TestRetry:
    def test_editor_retries_a_failed_version(self, failed: Document, editor: Client) -> None:
        page = editor.get(f"/biblioteca/{failed.id}/").content.decode()
        assert "Se agotó la cuota diaria de la IA" in page
        assert "Ninguna versión se pudo procesar" in page
        assert "se está procesando" not in page
        assert f"/biblioteca/{failed.id}/versiones/1/reintentar/" in page
        response = editor.post(f"/biblioteca/{failed.id}/versiones/1/reintentar/")
        assert response.status_code == 302
        assert versions_of(failed) == [(1, False, "processing")]
        job = latest_job(stage="queued")
        assert job.attempts == 0
        assert pipeline().run(job.id) is Stage.INDEXED
        assert versions_of(failed) == [(1, True, "ready")]
        event = AuditEvent.objects.get(action="library.version_retried")
        assert event.object_id == str(failed.id)
        assert event.metadata["version"] == 1

    def test_only_a_failed_version_can_be_retried(
        self, manual: None, editor: Client, legal: Department
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        [document] = all_documents()
        response = editor.post(f"/biblioteca/{document.id}/versiones/1/reintentar/")
        assert response.status_code == 422
        assert "Solo se puede reintentar" in response.content.decode()
        assert len(worker_rows(IngestionJob)) == 1

    def test_readers_cannot_retry(self, failed: Document, legal: Department) -> None:
        person("rita@empresa.mx", legal, "reader")
        reader = logged("rita@empresa.mx")
        page = reader.get(f"/biblioteca/{failed.id}/").content.decode()
        assert "reintentar" not in page
        assert reader.post(f"/biblioteca/{failed.id}/versiones/1/reintentar/").status_code == 404
        assert versions_of(failed) == [(1, False, "failed")]

    def test_archived_documents_are_not_retried(self, failed: Document, legal: Department) -> None:
        person("mario@empresa.mx", legal, "manager")
        manager = logged("mario@empresa.mx")
        manager.post(f"/biblioteca/{failed.id}/archivar/")
        response = manager.post(f"/biblioteca/{failed.id}/versiones/1/reintentar/")
        assert response.status_code == 404
        assert versions_of(failed) == [(1, False, "failed")]


class Recorder(DocumentProgressConsumer):
    """El consumer sin servidor: guarda lo que enviaría."""

    def __init__(self, user: User, document_id: UUID) -> None:
        super().__init__()
        self.scope = {"user": user, "url_route": {"kwargs": {"document_id": document_id}}}
        self.channel_layer = get_channel_layer()
        self.channel_name = async_to_sync(self.channel_layer.new_channel)()
        self.sent: list[str] = []
        self.accepted = False
        self.closed: int | None = None

    def accept(self, subprotocol: str | None = None, headers: Any = None) -> None:
        self.accepted = True

    def send(
        self, text_data: str | None = None, bytes_data: Any = None, close: Any = False
    ) -> None:
        assert text_data is not None
        self.sent.append(text_data)

    def close(self, code: Any = None, reason: Any = None) -> None:
        self.closed = code


class TestLiveProgress:
    def test_members_see_the_stage_of_each_version(
        self, manual: None, editor: Client, legal: Department
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        [document] = all_documents()
        reader = person("rita@empresa.mx", legal, "reader")
        page = editor.get(f"/biblioteca/{document.id}/").content.decode()
        assert f'ws-connect="/ws/documentos/{document.id}/avance/"' in page
        consumer = Recorder(reader, document.id)
        consumer.connect()
        assert consumer.accepted
        assert "Versión 1" in consumer.sent[-1]
        assert "En cola" in consumer.sent[-1]
        job = latest_job()
        now = timezone.now()
        with as_worker():
            jobs.claim(job.id, now, now + timedelta(minutes=20))
            jobs.advance(job.id, Stage.EXTRACTING, now, now + timedelta(minutes=20))
            jobs.progress(job.id, 10, 40, now, now + timedelta(minutes=20))
        consumer.ingestion_changed({})
        assert "Leyendo el texto" in consumer.sent[-1]
        assert "Página 10 de 40" in consumer.sent[-1]
        assert "Paso 2 de 5" in consumer.sent[-1]

    def test_when_nothing_is_left_the_page_refreshes(
        self, editor: Client, legal: Department
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        [document] = all_documents()
        eva = User.objects.get(email="eva@empresa.mx")
        consumer = Recorder(eva, document.id)
        consumer.connect()
        assert "Terminó el procesamiento" in consumer.sent[-1]
        assert f'hx-get="/biblioteca/{document.id}/"' in consumer.sent[-1]
        page = editor.get(f"/biblioteca/{document.id}/").content.decode()
        assert "ws-connect" not in page

    def test_outsiders_are_turned_away(
        self, manual: None, editor: Client, legal: Department
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        [document] = all_documents()
        sales = Department.objects.create(name="Ventas", slug="ventas")
        outsider = Recorder(person("otto@empresa.mx", sales, "manager"), document.id)
        outsider.connect()
        assert not outsider.accepted
        assert outsider.closed == NOT_FOUND
        assert outsider.sent == []

    def test_losing_access_stops_the_updates(
        self, manual: None, editor: Client, legal: Department
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        [document] = all_documents()
        reader = person("rita@empresa.mx", legal, "reader")
        consumer = Recorder(reader, document.id)
        consumer.connect()
        Membership.objects.filter(user=reader).delete()
        consumer.ingestion_changed({})
        assert consumer.closed == NOT_FOUND
        assert len(consumer.sent) == 1

    def test_the_worker_announces_changes_without_content(
        self, editor: Client, legal: Department, django_capture_on_commit_callbacks: Any
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        [document] = all_documents()
        layer = get_channel_layer()
        channel = async_to_sync(layer.new_channel)()
        async_to_sync(layer.group_add)(group_for(document.id), channel)
        job = latest_job()
        now = timezone.now()
        with django_capture_on_commit_callbacks(execute=True), as_worker():
            IngestionJob.objects.filter(id=job.id).update(stage="queued")
            jobs.claim(job.id, now, now + timedelta(minutes=20))
        message = async_to_sync(layer.receive)(channel)
        assert message == {"type": "ingestion.changed"}

    def test_anonymous_connections_are_rejected(self) -> None:
        assert handshake(b"http://testserver") == "websocket.close"

    def test_other_origins_are_rejected(self) -> None:
        assert handshake(b"https://otro.example") == "websocket.close"


def handshake(origin: bytes) -> str:
    """Abre la conexión contra la aplicación ASGI real, sin sesión. Devuelve la respuesta."""

    async def run() -> str:
        scope = {
            "type": "websocket",
            "path": f"/ws/documentos/{UUID(int=1)}/avance/",
            "headers": [(b"origin", origin), (b"host", b"testserver")],
            "query_string": b"",
            "subprotocols": [],
        }
        communicator: Any = ApplicationCommunicator(application, scope)  # type: ignore[no-untyped-call]
        await communicator.send_input({"type": "websocket.connect"})
        reply = await communicator.receive_output(timeout=5)
        await communicator.wait(timeout=5)
        return str(reply["type"])

    return async_to_sync(run)()


def test_progress_text_never_includes_document_content(
    manual: None, editor: Client, legal: Department
) -> None:
    send(editor, legal, text_pdf(POLICY), title="Viajes")
    [document] = all_documents()
    eva = User.objects.get(email="eva@empresa.mx")
    consumer = Recorder(eva, document.id)
    consumer.connect()
    assert "viaticos" not in consumer.sent[-1].lower()
    assert "Viajes" not in consumer.sent[-1]
