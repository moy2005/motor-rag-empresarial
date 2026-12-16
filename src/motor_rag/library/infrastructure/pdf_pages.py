"""Cuántas páginas tiene un PDF. Abrirlo es analizar un archivo que no es de confianza, así
que con extractor aislado se le pregunta a él (ADR 0017); sin él, se abre aquí."""

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Protocol

import pypdfium2

from motor_rag.library.domain.files import (
    CorruptFileError,
    EncryptedFileError,
    InspectionUnavailableError,
)

PDFIUM_PASSWORD_ERROR = 4
TIMEOUT_SECONDS = 30


class PdfPageCounter(Protocol):
    def count(self, path: Path) -> int:
        """Lanza `EncryptedFileError` o `CorruptFileError` si no se puede abrir."""
        ...


class LocalPdfPages:
    def count(self, path: Path) -> int:
        try:
            document = pypdfium2.PdfDocument(path)
        except pypdfium2.PdfiumError as error:
            if getattr(error, "err_code", None) == PDFIUM_PASSWORD_ERROR:
                raise EncryptedFileError from error
            raise CorruptFileError from error
        try:
            return len(document)
        finally:
            document.close()


class RemotePdfPages:
    def __init__(self, url: str) -> None:
        self._url = url.rstrip("/")

    def count(self, path: Path) -> int:
        with path.open("rb") as source:
            request = urllib.request.Request(  # noqa: S310 (URL de la configuración, red interna)
                f"{self._url}/pages/pdf",
                data=source,
                method="POST",
                headers={
                    "Content-Type": "application/pdf",
                    "Content-Length": str(path.stat().st_size),
                },
            )
            try:
                with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
                    answer = json.load(response)
            except urllib.error.HTTPError as error:
                error.close()
                raise InspectionUnavailableError from None
            except (urllib.error.URLError, TimeoutError, OSError, ValueError):
                raise InspectionUnavailableError from None
        if answer == {"error": "encrypted"}:
            raise EncryptedFileError
        if answer == {"error": "corrupt"}:
            raise CorruptFileError
        pages = answer.get("pages") if isinstance(answer, dict) else None
        if not isinstance(pages, int) or isinstance(pages, bool) or pages < 0:
            raise InspectionUnavailableError
        return pages
