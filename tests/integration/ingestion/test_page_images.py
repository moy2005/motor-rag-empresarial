"""Imagen de una página: se dibuja aparte, se guarda una vez y la web no abre el PDF."""

import io
import struct
import subprocess
import threading
import urllib.error
import urllib.request
import zlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from pytest_django.fixtures import Settings

from motor_rag.ingestion.application.viewer import PageImageUnavailableError
from motor_rag.ingestion.infrastructure import page_images, render_page
from motor_rag.ingestion.infrastructure.extractors import LocalExtractor
from motor_rag.ingestion.infrastructure.page_images import (
    LocalRenderer,
    RemoteRenderer,
    StoredPageImages,
    renderer,
)
from motor_rag.ingestion.infrastructure.render_page import RenderError
from motor_rag.ingestion.interface import extractor_server
from motor_rag.library.api import FileKind, VersionFile
from motor_rag.library.infrastructure.storage import LocalFileStorage
from tests.fixtures.pdfs import text_pdf
from tests.integration.ingestion.test_extractor_service import Cut, serve

PDF = text_pdf([["Primera pagina"], ["Segunda pagina", "con mas texto"]])
KEY = "ab/abcdef"


def size_of(png: bytes) -> tuple[int, int]:
    width, height = struct.unpack(">II", png[16:24])
    return width, height


def version_file(kind: FileKind) -> VersionFile:
    fields: dict[str, Any] = {
        name: None for name in VersionFile.__dataclass_fields__ if name not in {"kind"}
    }
    return VersionFile(**{**fields, "storage_key": KEY, "kind": kind})


class TestRender:
    def test_a_page_is_a_valid_png(self) -> None:
        image = render_page.render_page(PDF, 1)
        width, height = size_of(image)
        assert width == render_page.WIDTH
        assert height == pytest.approx(width * 792 / 612, abs=2)
        at = image.index(b"IDAT")
        length = struct.unpack(">I", image[at - 4 : at])[0]
        rows = zlib.decompress(image[at + 4 : at + 4 + length])
        assert len(rows) == height * (width * 3 + 1)
        assert set(rows[1 : width * 3 + 1]) == {255}  # el margen es blanco
        assert render_page.render_page(PDF, 2) != image

    @pytest.mark.parametrize(("data", "number"), [(PDF, 3), (b"%PDF-1.4 roto", 1)])
    def test_missing_page_or_damaged_file(self, data: bytes, number: int) -> None:
        with pytest.raises(RenderError):
            render_page.render_page(data, number)

    def test_a_slow_page_is_cut(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(render_page, "TIMEOUT_SECONDS", 0.001)
        with pytest.raises(RenderError):
            render_page.render_page(PDF, 1)

    def test_the_process_gets_no_secrets(self, monkeypatch: pytest.MonkeyPatch) -> None:
        seen: dict[str, str] = {}

        def run(*_args: object, env: dict[str, str], **_kwargs: object) -> object:
            seen.update(env)
            raise subprocess.TimeoutExpired("x", 1)

        monkeypatch.setenv("SECRETO_DE_PRUEBA", "no debe pasar")
        monkeypatch.setattr(subprocess, "run", run)
        with pytest.raises(RenderError):
            render_page.render_page(PDF, 1)
        assert "SECRETO_DE_PRUEBA" not in seen


class WithWord(LocalExtractor):
    """Como el extractor con LibreOffice, pero la conversión siempre da el mismo PDF."""

    def to_pdf(self, word: bytes) -> bytes | None:
        return PDF


@pytest.fixture
def url() -> Iterator[str]:
    yield from serve(extractor_server.server(WithWord(), host="127.0.0.1", port=0))


class TestService:
    def test_draws_and_converts(self, url: str) -> None:
        remote = RemoteRenderer(url)
        assert remote.render(PDF, 2) == LocalRenderer().render(PDF, 2)
        assert remote.convert(b"word") == PDF

    def test_failures_mean_no_image(self, url: str) -> None:
        with pytest.raises(PageImageUnavailableError):
            RemoteRenderer(url).render(PDF, 9)
        with pytest.raises(PageImageUnavailableError):
            RemoteRenderer("http://127.0.0.1:9").render(PDF, 1)

    @pytest.mark.parametrize("path", ["/render/pdf/0", "/render/pdf/x", "/render/pdf/1/2"])
    def test_strange_paths_do_not_exist(self, url: str, path: str) -> None:
        request = urllib.request.Request(f"{url}{path}", data=PDF, method="POST")  # noqa: S310
        with pytest.raises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(request, timeout=5)  # noqa: S310
        error.value.close()
        assert error.value.code == 404

    def test_without_libreoffice_word_has_no_image(self) -> None:
        for plain in serve(extractor_server.server(LocalExtractor(), host="127.0.0.1", port=0)):
            with pytest.raises(PageImageUnavailableError):
                RemoteRenderer(plain).convert(b"word")

    def test_something_that_is_not_an_image_is_rejected(self) -> None:
        from http.server import ThreadingHTTPServer

        for other in serve(ThreadingHTTPServer(("127.0.0.1", 0), Cut)):
            with pytest.raises(PageImageUnavailableError):
                RemoteRenderer(other).render(PDF, 1)

    def test_drawing_does_not_wait_for_ingestion(self) -> None:
        busy = extractor_server.server(LocalExtractor(), host="127.0.0.1", port=0)
        handler: Any = busy.RequestHandlerClass
        handler.slots = threading.BoundedSemaphore(1)
        handler.slots.acquire()
        for address in serve(busy):
            assert RemoteRenderer(address).render(PDF, 1)


class Counting:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def render(self, pdf: bytes, number: int) -> bytes:
        assert pdf == PDF
        self.calls.append(f"render {number}")
        return b"imagen"

    def convert(self, word: bytes) -> bytes:
        self.calls.append("convert")
        return PDF


class TestStored:
    @pytest.fixture(autouse=True)
    def storage(self, settings: Settings, tmp_path: Path) -> LocalFileStorage:
        settings.LIBRARY_STORAGE_DIR = tmp_path
        storage = LocalFileStorage(tmp_path)
        storage.save(KEY, io.BytesIO(PDF))
        return storage

    def test_is_drawn_once(self) -> None:
        drawer = Counting()
        images = StoredPageImages(drawer)
        assert images.image(version_file(FileKind.PDF), 1) == b"imagen"
        assert images.image(version_file(FileKind.PDF), 1) == b"imagen"
        assert drawer.calls == ["render 1"]

    def test_word_is_converted_once_for_all_its_pages(self) -> None:
        drawer = Counting()
        images = StoredPageImages(drawer)
        images.image(version_file(FileKind.DOCX), 1)
        images.image(version_file(FileKind.DOCX), 2)
        assert drawer.calls == ["convert", "render 1", "render 2"]

    def test_markdown_and_missing_files_have_no_image(self, storage: LocalFileStorage) -> None:
        with pytest.raises(PageImageUnavailableError):
            StoredPageImages(Counting()).image(version_file(FileKind.MARKDOWN), 1)
        storage.delete(KEY)
        with pytest.raises(PageImageUnavailableError):
            StoredPageImages(Counting()).image(version_file(FileKind.PDF), 1)

    def test_deleting_the_file_deletes_its_images(
        self, storage: LocalFileStorage, tmp_path: Path
    ) -> None:
        StoredPageImages(Counting()).image(version_file(FileKind.PDF), 1)
        storage.delete(KEY)
        assert not [p for p in tmp_path.rglob("*") if p.is_file()]

    def test_an_image_finished_after_deleting_is_not_kept(
        self, storage: LocalFileStorage, tmp_path: Path
    ) -> None:
        storage.delete(KEY)
        storage.save_derived(KEY, "1.png", b"imagen")
        assert not [p for p in tmp_path.rglob("*") if p.is_file()]


def test_with_an_extractor_the_web_never_opens_the_pdf(settings: Settings) -> None:
    settings.EXTRACTOR_URL = "http://extractor:8001"
    assert isinstance(renderer(), RemoteRenderer)
    settings.EXTRACTOR_URL = ""
    assert isinstance(page_images.renderer(), LocalRenderer)
