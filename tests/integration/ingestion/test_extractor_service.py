"""El extractor aislado y su cliente, de punta a punta por HTTP. Aquí corre sin LibreOffice ni
Tesseract; las pruebas con esas herramientas están en tests/extractor/."""

import io
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pypdfium2
import pytest
from django.test import Client
from pytest_django.fixtures import Settings

from motor_rag.access.models import Department
from motor_rag.ingestion.domain.jobs import ErrorCode, IngestionError, Stage
from motor_rag.ingestion.infrastructure.extractors import LocalExtractor
from motor_rag.ingestion.infrastructure.remote_extractor import (
    ExtractorUnavailableError,
    RemoteExtractor,
)
from motor_rag.ingestion.infrastructure.wiring import extractor
from motor_rag.ingestion.interface import extractor_server
from motor_rag.ingestion.models import IngestionJob, Page
from motor_rag.library.domain.files import (
    CorruptFileError,
    EncryptedFileError,
    InspectionUnavailableError,
)
from motor_rag.library.infrastructure import wiring as library_wiring
from motor_rag.library.infrastructure.pdf_pages import LocalPdfPages, RemotePdfPages
from motor_rag.library.models import FileBlob
from tests.fixtures.pdfs import text_pdf
from tests.integration.library.support import logged, person, send

POLICY = [["Politica de viajes", "Los viaticos se comprueban."], ["Anexo A", "Tarifas."]]


def serve(server: ThreadingHTTPServer) -> Iterator[str]:
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def url() -> Iterator[str]:
    yield from serve(extractor_server.server(LocalExtractor(), host="127.0.0.1", port=0))


def pages(url: str, data: bytes, kind: str) -> list[Any]:
    return list(RemoteExtractor(url).extract(io.BytesIO(data), kind))


class TestService:
    def test_gives_the_same_pages_as_extracting_here(self, url: str) -> None:
        remote = pages(url, text_pdf(POLICY), "pdf")
        local = list(LocalExtractor().extract(io.BytesIO(text_pdf(POLICY)), "pdf"))
        assert remote == local
        assert len(remote) == 2

    def test_markdown(self, url: str) -> None:
        [page] = pages(url, "# Guía\n\nTexto.".encode(), "markdown")
        assert page.text == "# Guía\n\nTexto."

    def test_damaged_file_keeps_its_cause(self, url: str) -> None:
        with pytest.raises(IngestionError) as error:
            pages(url, b"%PDF-1.4 roto", "pdf")
        assert error.value.error_code is ErrorCode.UNREADABLE_PDF

    def test_health_reports_its_tools(self, url: str) -> None:
        import urllib.request

        with urllib.request.urlopen(f"{url}/health", timeout=5) as response:  # noqa: S310
            assert json.load(response) == {"office": False, "ocr": False}

    def test_unknown_kind_is_not_found(self, url: str) -> None:
        with pytest.raises(ExtractorUnavailableError, match="404"):
            pages(url, b"x", "exe")

    def test_too_large_is_permanent(self, url: str, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(extractor_server, "MAX_BYTES", 10)
        with pytest.raises(IngestionError) as error:
            pages(url, text_pdf(POLICY), "pdf")
        assert error.value.error_code is ErrorCode.FILE_TOO_LARGE

    def test_busy_extractor_is_transient(self) -> None:
        busy = extractor_server.server(LocalExtractor(), host="127.0.0.1", port=0)
        busy.RequestHandlerClass.slots = threading.BoundedSemaphore(1)  # type: ignore[attr-defined]
        busy.RequestHandlerClass.slots.acquire()  # type: ignore[attr-defined]
        for url in serve(busy):
            with pytest.raises(ExtractorUnavailableError, match="503"):
                pages(url, text_pdf(POLICY), "pdf")

    def test_unreachable_extractor_is_transient(self) -> None:
        with pytest.raises(ExtractorUnavailableError):
            pages("http://127.0.0.1:9", text_pdf(POLICY), "pdf")


class Cut(BaseHTTPRequestHandler):
    """Manda una página y se corta sin decir que terminó, como un extractor que murió."""

    body = b'{"page": {"number": 1, "text": "a", "method": "pdf-text"}}\n'

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, *_: object) -> None:
        return


class Garbage(Cut):
    body = b"no es json\n"


@pytest.mark.parametrize("handler", [Cut, Garbage])
def test_a_cut_or_broken_answer_is_transient(handler: type[Cut]) -> None:
    for url in serve(ThreadingHTTPServer(("127.0.0.1", 0), handler)):
        with pytest.raises(ExtractorUnavailableError):
            pages(url, b"datos", "pdf")


class TestWorkerUsesTheService:
    def test_setting_picks_the_extractor(self, settings: Settings) -> None:
        settings.EXTRACTOR_URL = "http://extractor:8001"
        assert isinstance(extractor(), RemoteExtractor)
        settings.EXTRACTOR_URL = ""
        assert isinstance(extractor(), LocalExtractor)

    @pytest.mark.django_db
    def test_ingestion_through_the_service(
        self, url: str, settings: Settings, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        settings.LIBRARY_STORAGE_DIR = tmp_path
        settings.EXTRACTOR_URL = url

        def never(*_args: object) -> None:
            raise AssertionError("la web no debe abrir PDF")

        monkeypatch.setattr(LocalPdfPages, "count", never)
        legal = Department.objects.create(name="Legal", slug="legal")
        person("eva@empresa.mx", legal, "editor")
        editor: Client = logged("eva@empresa.mx")
        send(editor, legal, text_pdf(POLICY), title="Viajes")
        from motor_rag.ingestion.infrastructure.worker_role import as_worker

        with as_worker():
            assert IngestionJob.objects.get().stage == Stage.INDEXED
            assert Page.objects.count() == 2
        assert FileBlob.objects.get().page_count == 2


class TestUploadAsksTheService:
    """Al subir, la web pregunta las páginas al extractor en vez de abrir el PDF (ADR 0017)."""

    def test_counts_pages(self, url: str, tmp_path: Path) -> None:
        assert RemotePdfPages(url).count(write(tmp_path, text_pdf(POLICY))) == 2

    def test_damaged_pdf_is_corrupt(self, url: str, tmp_path: Path) -> None:
        with pytest.raises(CorruptFileError):
            RemotePdfPages(url).count(write(tmp_path, b"%PDF-1.4 roto"))

    def test_encrypted_pdf_keeps_its_cause(
        self, url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def locked(*_args: object) -> None:
            raise pypdfium2.PdfiumError("password", err_code=extractor_server.PDFIUM_PASSWORD_ERROR)

        monkeypatch.setattr(pypdfium2, "PdfDocument", locked)
        with pytest.raises(EncryptedFileError):
            RemotePdfPages(url).count(write(tmp_path, text_pdf(POLICY)))

    def test_unreachable_extractor_rejects_the_upload(self, tmp_path: Path) -> None:
        with pytest.raises(InspectionUnavailableError):
            RemotePdfPages("http://127.0.0.1:9").count(write(tmp_path, text_pdf(POLICY)))

    @pytest.mark.parametrize("handler", [Cut, Garbage])
    def test_strange_answers_reject_the_upload(self, handler: type[Cut], tmp_path: Path) -> None:
        for url in serve(ThreadingHTTPServer(("127.0.0.1", 0), handler)):
            with pytest.raises(InspectionUnavailableError):
                RemotePdfPages(url).count(write(tmp_path, text_pdf(POLICY)))

    def test_setting_picks_the_counter(self, settings: Settings) -> None:
        settings.EXTRACTOR_URL = "http://extractor:8001"
        assert isinstance(library_wiring.pdf_pages(), RemotePdfPages)
        settings.EXTRACTOR_URL = ""
        assert isinstance(library_wiring.pdf_pages(), LocalPdfPages)

    @pytest.mark.django_db
    def test_upload_waits_for_the_extractor(self, settings: Settings, tmp_path: Path) -> None:
        settings.LIBRARY_STORAGE_DIR = tmp_path
        settings.EXTRACTOR_URL = "http://127.0.0.1:9"
        legal = Department.objects.create(name="Legal", slug="legal")
        person("eva@empresa.mx", legal, "editor")
        response = send(logged("eva@empresa.mx"), legal, text_pdf(POLICY), title="Viajes")
        assert "No se pudo revisar el archivo en este momento" in response.content.decode()
        assert not FileBlob.objects.exists()


def write(folder: Path, data: bytes) -> Path:
    path = folder / "archivo.pdf"
    path.write_bytes(data)
    return path
