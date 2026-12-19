"""Imagen de una página: la dibuja el extractor aislado y se guarda junto al archivo.

La web no abre documentos (ADR 0017). Sin `EXTRACTOR_URL` (plan gratuito y pruebas) un PDF
se dibuja aquí, en un proceso aparte; Word no tiene imagen porque hace falta LibreOffice.
"""

import http.client
import urllib.error
import urllib.request
from typing import Protocol

from django.conf import settings

from motor_rag.ingestion.application.viewer import PageImageUnavailableError
from motor_rag.ingestion.infrastructure.render_page import RenderError, render_page
from motor_rag.library.api import (
    FileKind,
    VersionFile,
    open_version_file,
    read_derived,
    save_derived,
)

RENDER_TIMEOUT_SECONDS = 30
CONVERT_TIMEOUT_SECONDS = 60


class Renderer(Protocol):
    def render(self, pdf: bytes, number: int) -> bytes: ...

    def convert(self, word: bytes) -> bytes:
        """El mismo PDF del que salieron las coordenadas."""
        ...


class LocalRenderer:
    def render(self, pdf: bytes, number: int) -> bytes:
        try:
            return render_page(pdf, number)
        except RenderError as error:
            raise PageImageUnavailableError from error

    def convert(self, word: bytes) -> bytes:  # noqa: ARG002 (firma del puerto)
        raise PageImageUnavailableError


class RemoteRenderer:
    def __init__(self, url: str) -> None:
        self._url = url.rstrip("/")

    def render(self, pdf: bytes, number: int) -> bytes:
        return self._post(f"/render/pdf/{number}", pdf, "image/png", RENDER_TIMEOUT_SECONDS)

    def convert(self, word: bytes) -> bytes:
        return self._post("/convert/docx", word, "application/pdf", CONVERT_TIMEOUT_SECONDS)

    def _post(self, path: str, data: bytes, expected: str, seconds: int) -> bytes:
        request = urllib.request.Request(  # noqa: S310 (URL de la configuración, red interna)
            f"{self._url}{path}",
            data=data,
            method="POST",
            headers={"Content-Type": "application/octet-stream"},
        )
        try:
            with urllib.request.urlopen(request, timeout=seconds) as response:  # noqa: S310
                if response.headers.get_content_type() != expected:
                    raise PageImageUnavailableError
                body: bytes = response.read()
                return body
        except urllib.error.HTTPError as error:
            error.close()
            raise PageImageUnavailableError from None
        except (OSError, http.client.HTTPException) as error:
            raise PageImageUnavailableError from error


def renderer() -> Renderer:
    return RemoteRenderer(settings.EXTRACTOR_URL) if settings.EXTRACTOR_URL else LocalRenderer()


class StoredPageImages:
    """Cada imagen se dibuja una vez por archivo y se borra con él."""

    def __init__(self, renderer: Renderer) -> None:
        self._renderer = renderer

    def image(self, file: VersionFile, number: int) -> bytes:
        name = f"{number}.png"
        saved = read_derived(file.storage_key, name)
        if saved is None:
            saved = self._renderer.render(self._pdf(file), number)
            save_derived(file.storage_key, name, saved)
        return saved

    def _pdf(self, file: VersionFile) -> bytes:
        if file.kind not in {FileKind.PDF, FileKind.DOCX}:
            raise PageImageUnavailableError
        if file.kind is FileKind.DOCX:
            converted = read_derived(file.storage_key, "documento.pdf")
            if converted is not None:
                return converted
        try:
            with open_version_file(file.storage_key) as source:
                original = source.read()
        except OSError as error:
            raise PageImageUnavailableError from error
        if file.kind is FileKind.PDF:
            return original
        converted = self._renderer.convert(original)
        save_derived(file.storage_key, "documento.pdf", converted)
        return converted
