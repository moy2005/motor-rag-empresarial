"""Ingesta de punta a punta con la base real: trabajos, páginas, publicación, recuperación y RLS.

Cierre de la fase 5 que cubre este PR: un worker interrumpido no pierde ni duplica datos; un
archivo dañado muestra su causa; una versión nueva no deja el documento fuera de servicio.
"""

import hashlib
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from celery import current_app
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, IntegrityError, transaction
from django.test import Client
from django.utils import timezone
from pytest_django.fixtures import Settings

from motor_rag.access.api import acting_as
from motor_rag.access.models import Department
from motor_rag.ai.api import AIQuotaExceededError, FakeEmbeddings, vector_for
from motor_rag.identity.models import User
from motor_rag.ingestion.domain.jobs import ErrorCode, Stage
from motor_rag.ingestion.infrastructure import wiring
from motor_rag.ingestion.infrastructure.wiring import (
    CeleryDispatcher,
    dispatcher,
    jobs,
    pipeline,
)
from motor_rag.ingestion.infrastructure.worker_role import as_worker
from motor_rag.ingestion.interface import tasks
from motor_rag.ingestion.models import (
    Chunk,
    ChunkEmbedding,
    ChunkingProfile,
    ChunkRegion,
    EmbeddingModel,
    IngestionJob,
    Page,
)
from motor_rag.library.models import Document, DocumentVersion, FileBlob
from tests.fixtures.office import docx_with
from tests.fixtures.pdfs import table_pdf, text_pdf
from tests.integration.library.support import all_documents, drain, logged, person, send

pytestmark = pytest.mark.django_db

POLICY = [
    ["Politica de viajes", "Los viaticos se comprueban en 10 dias habiles."],
    ["Anexo A", "Tabla de tarifas por ciudad."],
]


@pytest.fixture(autouse=True)
def storage_dir(settings: Settings, tmp_path: Path) -> Path:
    settings.LIBRARY_STORAGE_DIR = tmp_path / "archivos"
    settings.LIBRARY_MAX_UPLOAD_BYTES = 1024 * 1024
    return tmp_path / "archivos"


@pytest.fixture
def manual(settings: Settings) -> None:
    """Los trabajos quedan en cola; la prueba decide cuándo corren."""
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


def versions_of(document: Document) -> list[tuple[int, bool, str]]:
    rows = worker_rows(DocumentVersion, document=document)
    return sorted((v.version_number, v.is_active, v.status) for v in rows)


def only_job(**filters: Any) -> IngestionJob:
    [job] = worker_rows(IngestionJob, **filters)
    assert isinstance(job, IngestionJob)
    return job


def upload_version(client: Client, document: Document, data: bytes, name: str) -> None:
    client.post(f"/biblioteca/{document.id}/version/", {"file": SimpleUploadedFile(name, data)})


class TestHappyPath:
    def test_pdf_pages_keep_text_and_boxes(self, editor: Client, legal: Department) -> None:
        send(editor, legal, text_pdf(POLICY), title="Viajes")
        [document] = all_documents()
        assert versions_of(document) == [(1, True, "ready")]
        job = only_job()
        assert job.stage == Stage.INDEXED
        assert (job.attempts, job.pages_done, job.pages_total) == (1, 2, 2)
        pages = sorted(worker_rows(Page), key=lambda p: p.page_number)
        assert [p.page_number for p in pages] == [1, 2]
        assert "viaticos se comprueban" in pages[0].text
        assert pages[0].extraction_method == "pdf-text"
        assert not pages[0].needs_ocr
        assert pages[0].width == 612
        texts = [box[0] for box in pages[0].boxes]
        assert any("Politica de viajes" in text for text in texts)
        assert all(0 <= v <= 1 for box in pages[0].boxes for v in box[1:])

    def test_blank_pdf_page_is_marked_for_ocr(self, editor: Client, legal: Department) -> None:
        send(editor, legal, text_pdf([[]]), title="Escaneo")
        [page] = worker_rows(Page)
        assert page.needs_ocr
        assert only_job().stage == Stage.INDEXED

    def test_markdown_and_word_become_one_page(self, editor: Client, legal: Department) -> None:
        send(editor, legal, "# Guía\n\nBienvenida al equipo.\n".encode(), name="guia.md")
        send(editor, legal, docx_with(["Contrato marco", "Cláusula primera."]), name="c.docx")
        pages = {p.extraction_method: p.text for p in worker_rows(Page)}
        assert "Bienvenida al equipo." in pages["markdown"]
        assert pages["docx-text"] == "Contrato marco\nCláusula primera."

    def test_celery_task_runs_the_job(
        self, manual: None, editor: Client, legal: Department
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        job = only_job()
        assert tasks.run_job(str(job.id)) == "indexed"
        assert tasks.run_job(str(job.id)) is None


class TestChunks:
    def test_pdf_chunks_know_their_section_and_place(
        self, editor: Client, legal: Department
    ) -> None:
        send(editor, legal, text_pdf(POLICY), title="Viajes")
        chunks = sorted(worker_rows(Chunk), key=lambda c: c.chunk_index)
        assert chunks
        assert "viaticos se comprueban" in chunks[0].content
        assert all(0 < c.token_count <= 500 for c in chunks)
        [profile] = worker_rows(ChunkingProfile)
        assert (profile.max_tokens, profile.overlap_tokens) == (500, 75)
        assert profile.tokenizer.startswith("bge-m3@")
        regions = worker_rows(ChunkRegion, chunk__in=chunks)
        assert regions
        pages = {p.id: p.page_number for p in worker_rows(Page)}
        assert {pages[r.page_id] for r in regions} <= {1, 2}
        assert all(0 <= r.x0 <= r.x1 <= 1 and 0 <= r.y0 <= r.y1 <= 1 for r in regions)

    def test_markdown_chunks_follow_headings(self, editor: Client, legal: Department) -> None:
        text = (
            "# Guía\n\n## Viajes\n\nSe reservan con tiempo.\n\n"
            "## Compras\n\nCon tres cotizaciones.\n"
        )
        send(editor, legal, text.encode(), name="guia.md")
        paths = sorted((c.heading_path, c.content) for c in worker_rows(Chunk))
        assert paths == [
            (["Guía", "Compras"], "Con tres cotizaciones."),
            (["Guía", "Viajes"], "Se reservan con tiempo."),
        ]

    def test_running_again_replaces_chunks(
        self, manual: None, editor: Client, legal: Department
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        job = only_job()
        pipeline().run(job.id)
        before = sorted(c.content for c in worker_rows(Chunk))
        with as_worker():
            IngestionJob.objects.filter(id=job.id).update(stage=Stage.QUEUED)
        pipeline().run(job.id)
        assert sorted(c.content for c in worker_rows(Chunk)) == before
        assert len(worker_rows(ChunkingProfile)) == 1


class TestVectors:
    def test_every_chunk_gets_a_vector_of_the_model(
        self, editor: Client, legal: Department
    ) -> None:
        send(editor, legal, text_pdf(POLICY), title="Viajes")
        chunks = worker_rows(Chunk)
        vectors = worker_rows(ChunkEmbedding)
        assert len(vectors) == len(chunks) > 0
        [fake] = worker_rows(EmbeddingModel, provider="fake")
        assert {v.embedding_model_id for v in vectors} == {fake.id}
        by_chunk = {v.chunk_id: v.embedding for v in vectors}
        for chunk in chunks:
            assert by_chunk[chunk.id] == pytest.approx(vector_for(chunk.content))

    def test_content_hash_cannot_drift_from_content(
        self, editor: Client, legal: Department
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        [chunk, *_] = worker_rows(Chunk)
        assert chunk.content_hash == hashlib.sha256(chunk.content.encode()).hexdigest()
        with pytest.raises(IntegrityError), as_worker():
            Chunk.objects.create(
                version_id=chunk.version_id,
                profile_id=chunk.profile_id,
                chunk_index=99,
                content="otro texto",
                token_count=2,
                content_hash=chunk.content_hash,
            )

    def test_only_one_model_can_be_active_per_provider(self) -> None:
        with pytest.raises(IntegrityError), transaction.atomic():
            EmbeddingModel.objects.create(
                provider="cloudflare", name="modelo", dimensions=1024, is_active=True
            )
        # Otro proveedor tiene el suyo (ADR 0032).
        EmbeddingModel.objects.create(
            provider="otro", name="modelo", dimensions=1024, is_active=True
        )

    def test_one_candidate_per_provider_and_never_the_active_one(self) -> None:
        EmbeddingModel.objects.create(provider="otro", name="a", dimensions=1024, is_candidate=True)
        with pytest.raises(IntegrityError), transaction.atomic():
            EmbeddingModel.objects.create(
                provider="otro", name="b", dimensions=1024, is_candidate=True
            )
        with pytest.raises(IntegrityError), transaction.atomic():
            EmbeddingModel.objects.create(
                provider="otro", name="c", dimensions=1024, is_active=True, is_candidate=True
            )

    def test_bge_m3_is_registered_as_the_active_model(self) -> None:
        [active] = worker_rows(EmbeddingModel, is_active=True)
        assert worker_rows(EmbeddingModel, name="@cf/qwen/qwen3-embedding-0.6b", is_active=False)
        assert (active.provider, active.name, active.dimensions) == (
            "cloudflare",
            "@cf/baai/bge-m3",
            1024,
        )

    def test_a_new_version_reuses_vectors_of_identical_text(
        self, manual: None, editor: Client, legal: Department, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        [document] = all_documents()
        pipeline().run(only_job().id)
        changed = [POLICY[0], ["Anexo B", "Tarifas nuevas por ciudad."]]
        upload_version(editor, document, text_pdf(changed), "v2.pdf")
        embedder = FakeEmbeddings()
        monkeypatch.setattr(wiring, "embedding_provider", lambda *_, **__: embedder)
        pipeline().run(only_job(stage=Stage.QUEUED).id)
        sent = [text for call in embedder.calls for text in call]
        assert sent
        assert all("viaticos" not in text for text in sent)  # la página 1 no cambió
        assert len(worker_rows(ChunkEmbedding)) == len(worker_rows(Chunk))

    def test_running_again_does_not_call_the_ai(
        self, manual: None, editor: Client, legal: Department, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        job = only_job()
        pipeline().run(job.id)
        vectors = {v.id for v in worker_rows(ChunkEmbedding)}
        embedder = FakeEmbeddings()
        monkeypatch.setattr(wiring, "embedding_provider", lambda *_, **__: embedder)
        with as_worker():
            IngestionJob.objects.filter(id=job.id).update(stage=Stage.QUEUED)
        assert pipeline().run(job.id) is Stage.INDEXED
        assert embedder.calls == []
        assert {v.id for v in worker_rows(ChunkEmbedding)} == vectors

    def test_exhausted_quota_shows_its_cause(
        self, manual: None, editor: Client, legal: Department, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        [document] = all_documents()

        class Exhausted(FakeEmbeddings):
            def embed(self, texts: list[str]) -> list[list[float]]:
                raise AIQuotaExceededError(str(len(texts)))

        monkeypatch.setattr(wiring, "embedding_provider", lambda *_, **__: Exhausted())
        assert pipeline().run(only_job().id) is Stage.FAILED
        assert only_job().error_code == ErrorCode.AI_QUOTA
        assert versions_of(document) == [(1, False, "failed")]
        page = editor.get(f"/biblioteca/{document.id}/").content.decode()
        assert "Se agotó la cuota diaria de la IA" in page


class TestPublishing:
    def test_first_version_waits_until_processed(
        self, manual: None, editor: Client, legal: Department
    ) -> None:
        response = send(editor, legal, text_pdf(POLICY), title="Viajes")
        [document] = all_documents()
        assert versions_of(document) == [(1, False, "processing")]
        page = editor.get(response["Location"]).content.decode()
        assert "Procesando" in page
        assert "se está procesando" in page
        assert editor.get(f"/biblioteca/{document.id}/descargar/").status_code == 404
        assert "Procesando" in editor.get("/biblioteca/").content.decode()
        pipeline().run(only_job().id)
        assert versions_of(document) == [(1, True, "ready")]

    def test_old_version_answers_while_the_new_one_is_processed(
        self, settings: Settings, editor: Client, legal: Department
    ) -> None:
        send(editor, legal, text_pdf(POLICY), title="Viajes")
        [document] = all_documents()
        settings.INGESTION_DISPATCHER = "manual"
        upload_version(editor, document, text_pdf([["Version 2"]]), "v2.pdf")
        assert versions_of(document) == [(1, True, "ready"), (2, False, "processing")]
        download = editor.get(f"/biblioteca/{document.id}/descargar/")
        assert download.status_code == 200
        drain(download)
        pipeline().run(only_job(stage="queued").id)
        assert versions_of(document) == [(1, False, "ready"), (2, True, "ready")]

    def test_a_slower_older_version_does_not_replace_a_newer_one(
        self, settings: Settings, editor: Client, legal: Department
    ) -> None:
        send(editor, legal, text_pdf(POLICY), title="Viajes")
        [document] = all_documents()
        settings.INGESTION_DISPATCHER = "manual"
        upload_version(editor, document, text_pdf([["Version 2"]]), "v2.pdf")
        upload_version(editor, document, text_pdf([["Version 3"]]), "v3.pdf")
        queued = {
            v.version_number: only_job(version=v).id
            for v in worker_rows(DocumentVersion, document=document, version_number__gt=1)
        }
        pipeline().run(queued[3])
        pipeline().run(queued[2])
        assert versions_of(document) == [
            (1, False, "ready"),
            (2, False, "ready"),
            (3, True, "ready"),
        ]


class TestFailures:
    def test_damaged_file_shows_its_cause(
        self, manual: None, editor: Client, legal: Department, storage_dir: Path
    ) -> None:
        response = send(editor, legal, text_pdf(POLICY), title="Viajes")
        [blob] = FileBlob.objects.all()
        (storage_dir / blob.storage_key).write_bytes(b"%PDF-1.4 roto")
        assert pipeline().run(only_job().id) is Stage.FAILED
        assert only_job().error_code == ErrorCode.UNREADABLE_PDF
        [document] = all_documents()
        assert versions_of(document) == [(1, False, "failed")]
        page = editor.get(response["Location"]).content.decode()
        assert "No se pudo procesar" in page
        assert "El PDF está dañado" in page
        assert worker_rows(Page) == []

    def test_missing_file_shows_its_cause(
        self, manual: None, editor: Client, legal: Department, storage_dir: Path
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        [blob] = FileBlob.objects.all()
        (storage_dir / blob.storage_key).unlink()
        assert pipeline().run(only_job().id) is Stage.FAILED
        assert only_job().error_code == ErrorCode.FILE_MISSING


class TestInterruptedWorker:
    def test_recovery_resumes_without_duplicating_pages(
        self, manual: None, editor: Client, legal: Department
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        job = only_job()
        now = timezone.now()
        # Un intento tomó el trabajo, guardó una página y murió sin avisar.
        with as_worker():
            jobs.claim(job.id, now, now + timedelta(minutes=20))
            jobs.advance(job.id, Stage.EXTRACTING, now, now + timedelta(minutes=20))
            Page.objects.create(version_id=job.version_id, page_number=1, extraction_method="x")
        assert pipeline().run(job.id) is None  # su plazo sigue vigente: nadie más lo toma
        with as_worker():
            assert jobs.requeue_stalled(now) == []
            assert jobs.requeue_stalled(now + timedelta(minutes=21)) == [job.id]
        assert pipeline().run(job.id) is Stage.INDEXED
        assert sorted(p.page_number for p in worker_rows(Page)) == [1, 2]
        assert only_job().attempts == 2

    def test_lost_message_is_sent_again(
        self, settings: Settings, manual: None, editor: Client, legal: Department
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        job = only_job()
        with as_worker():
            IngestionJob.objects.filter(id=job.id).update(
                updated_at=timezone.now() - timedelta(minutes=6)
            )
        settings.INGESTION_DISPATCHER = "inline"
        assert tasks.recover() == 1
        assert only_job().stage == Stage.INDEXED

    def test_gives_up_after_three_attempts(
        self, manual: None, editor: Client, legal: Department
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        job = only_job()
        with as_worker():
            IngestionJob.objects.filter(id=job.id).update(attempts=3)
        assert pipeline().run(job.id) is Stage.FAILED
        assert only_job().error_code == ErrorCode.TOO_MANY_ATTEMPTS

    def test_transient_error_leaves_the_job_ready_to_retry(
        self, manual: None, editor: Client, legal: Department, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        job = only_job()

        def broken(*args: object, **kwargs: object) -> None:
            raise ConnectionError

        monkeypatch.setattr(
            "motor_rag.ingestion.infrastructure.repository.DjangoPageStore.replace", broken
        )
        with pytest.raises(ConnectionError):
            pipeline().run(job.id)
        assert only_job().stage == Stage.QUEUED
        monkeypatch.undo()
        assert pipeline().run(job.id) is Stage.INDEXED


class TestDispatch:
    def test_celery_receives_the_job_only_after_commit(
        self,
        settings: Settings,
        editor: Client,
        legal: Department,
        monkeypatch: pytest.MonkeyPatch,
        django_capture_on_commit_callbacks: Any,
    ) -> None:
        sent: list[tuple[str, list[str]]] = []
        monkeypatch.setattr(
            current_app, "send_task", lambda name, args, **_: sent.append((name, args))
        )
        settings.INGESTION_DISPATCHER = "celery"
        with django_capture_on_commit_callbacks(execute=False) as callbacks:
            send(editor, legal, text_pdf(POLICY))
        assert sent == []
        for callback in callbacks:
            callback()
        assert sent == [("ingestion.run", [str(only_job().id)])]

    def test_without_the_queue_the_document_is_saved_and_waits(
        self,
        settings: Settings,
        editor: Client,
        legal: Department,
        django_capture_on_commit_callbacks: Any,
    ) -> None:
        """Antes daba un error después de guardarlo, y la persona lo subía dos veces."""
        settings.INGESTION_DISPATCHER = "celery"
        settings.CELERY_BROKER_URL = "redis://127.0.0.1:1/0"
        with django_capture_on_commit_callbacks(execute=True):
            response = send(editor, legal, text_pdf(POLICY))
        assert response.status_code == 302
        assert only_job().stage == Stage.QUEUED  # la recuperación periódica lo vuelve a mandar

    def test_dispatcher_follows_the_setting(self, settings: Settings) -> None:
        settings.INGESTION_DISPATCHER = "celery"
        assert isinstance(dispatcher(), CeleryDispatcher)


class TestSecurity:
    def test_pages_follow_the_read_rules(self, editor: Client, legal: Department) -> None:
        send(editor, legal, text_pdf(POLICY), title="Viajes")
        reader = person("rita@empresa.mx", legal, "reader")
        sales = Department.objects.create(name="Ventas", slug="ventas")
        outsider = person("otto@empresa.mx", sales, "manager")
        with acting_as(reader.id):
            assert Page.objects.count() == 2
            assert IngestionJob.objects.count() == 1
        chunks = len(worker_rows(Chunk))
        regions = len(worker_rows(ChunkRegion))
        vectors = len(worker_rows(ChunkEmbedding))
        with acting_as(reader.id):
            assert Chunk.objects.count() == chunks
            assert ChunkRegion.objects.count() == regions
            assert ChunkEmbedding.objects.count() == vectors
        with acting_as(outsider.id):
            assert Page.objects.count() == 0
            assert IngestionJob.objects.count() == 0
            assert Chunk.objects.count() == 0
            assert ChunkRegion.objects.count() == 0
            assert ChunkEmbedding.objects.count() == 0

    def test_web_role_cannot_write_pages_or_move_jobs(
        self, editor: Client, legal: Department
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        eva = User.objects.get(email="eva@empresa.mx")
        job = only_job()
        with acting_as(eva.id):
            assert Page.objects.filter(version_id=job.version_id).update(text="cambiado") == 0
            assert IngestionJob.objects.filter(id=job.id).update(stage="queued") == 0
            assert Page.objects.filter(version_id=job.version_id).delete()[0] == 0
            assert Chunk.objects.filter(version_id=job.version_id).update(content="x") == 0
            assert Chunk.objects.filter(version_id=job.version_id).delete()[0] == 0
            assert ChunkEmbedding.objects.filter(chunk__version_id=job.version_id).delete()[0] == 0
            with pytest.raises(DatabaseError), transaction.atomic():
                Page.objects.create(version_id=job.version_id, page_number=9, extraction_method="x")
        assert only_job().stage == Stage.INDEXED

    def test_purge_removes_pages_and_jobs(
        self, editor: Client, legal: Department, django_capture_on_commit_callbacks: Any
    ) -> None:
        send(editor, legal, text_pdf(POLICY))
        [document] = all_documents()
        person("mario@empresa.mx", legal, "manager")
        manager = logged("mario@empresa.mx")
        manager.post(f"/biblioteca/{document.id}/archivar/")
        with django_capture_on_commit_callbacks(execute=True):
            manager.post(f"/biblioteca/{document.id}/eliminar/", {"confirm": "on"})
        assert worker_rows(Page) == []
        assert worker_rows(IngestionJob) == []
        assert worker_rows(Chunk) == []
        assert worker_rows(ChunkRegion) == []
        assert worker_rows(ChunkEmbedding) == []


TOPES = [
    ["Concepto", "Nacional", "Internacional"],
    ["Alimentos", "750 pesos", "70 dolares"],
    ["Traslados", "400 pesos", "40 dolares"],
]
TOPES_MD = (
    "| Concepto | Nacional | Internacional |\n"
    "| --- | --- | --- |\n"
    "| Alimentos | 750 pesos | 70 dolares |\n"
    "| Traslados | 400 pesos | 40 dolares |"
)


class TestTablesAndReprocessing:
    def test_a_pdf_table_reaches_its_chunk_by_rows(self, editor: Client, legal: Department) -> None:
        send(editor, legal, table_pdf(TOPES), title="Topes")
        [chunk] = worker_rows(Chunk)
        assert chunk.content == TOPES_MD
        [region] = worker_rows(ChunkRegion)
        assert region.x1 - region.x0 > 0.5  # cubre las tres columnas

    def test_reprocessing_updates_what_was_read_before(
        self, editor: Client, legal: Department, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        target = "motor_rag.ingestion.application.pipeline.with_tables"
        with monkeypatch.context() as before:
            before.setattr(target, lambda page: page)
            send(editor, legal, table_pdf(TOPES), title="Topes")
        assert "|" not in worker_rows(Chunk)[0].content
        [document] = all_documents()
        call_command("reprocesar")
        [chunk] = worker_rows(Chunk)
        assert chunk.content == TOPES_MD
        assert len(worker_rows(ChunkEmbedding)) == 1
        assert versions_of(document) == [(1, True, "ready")]

    def test_reprocessing_the_same_text_keeps_vectors_and_places(
        self, editor: Client, legal: Department
    ) -> None:
        send(editor, legal, text_pdf(POLICY), title="Viajes")

        def places() -> list[tuple[Any, float, float]]:
            return sorted((r.chunk_id, r.x0, r.y0) for r in worker_rows(ChunkRegion))

        before = places()
        vectors = {v.chunk_id for v in worker_rows(ChunkEmbedding)}
        assert len(before) == 2
        call_command("reprocesar")
        assert places() == before
        assert {v.chunk_id for v in worker_rows(ChunkEmbedding)} == vectors

    def test_a_document_stays_published_if_reprocessing_fails(
        self, editor: Client, legal: Department, storage_dir: Path
    ) -> None:
        send(editor, legal, table_pdf(TOPES), title="Topes")
        [document] = all_documents()
        for file in [path for path in storage_dir.rglob("*") if path.is_file()]:
            file.unlink()
        call_command("reprocesar")
        assert versions_of(document) == [(1, True, "ready")]
        assert worker_rows(Chunk)[0].content == TOPES_MD

    def test_only_the_chosen_kinds_and_only_once(
        self, editor: Client, legal: Department, settings: Settings
    ) -> None:
        send(editor, legal, table_pdf(TOPES), title="Topes")
        send(editor, legal, b"# Guia\n\nHola.\n", name="guia.md")
        settings.INGESTION_DISPATCHER = "manual"
        call_command("reprocesar")
        assert len(worker_rows(IngestionJob, stage=Stage.QUEUED)) == 1
        call_command("reprocesar", "--tipo", "pdf", "markdown")
        assert len(worker_rows(IngestionJob, stage=Stage.QUEUED)) == 2

    def test_the_web_role_cannot_reprocess(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def denied(*_args: object, **_kwargs: object) -> None:
            raise DatabaseError("permission denied")

        monkeypatch.setattr("motor_rag.ingestion.management.commands.reprocesar.reprocess", denied)
        with pytest.raises(CommandError, match="worker"):
            call_command("reprocesar")
