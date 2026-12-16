"""Cliente del extractor aislado (ADR 0017). Envía el archivo y recibe las páginas una a una,
así el worker informa el avance mientras el extractor sigue leyendo."""

import json
import os
import urllib.error
import urllib.request
from collections.abc import Iterator
from typing import BinaryIO

from motor_rag.ingestion.domain.jobs import ErrorCode, IngestionError
from motor_rag.ingestion.domain.pages import ExtractedPage, page_from_dict

# Espera máxima entre una página y la siguiente: el OCR de una página tarda segundos, no minutos.
READ_TIMEOUT_SECONDS = 300


class ExtractorUnavailableError(ConnectionError):
    """El extractor no respondió o cortó a la mitad: transitorio, se reintenta."""


class RemoteExtractor:
    def __init__(self, url: str) -> None:
        self._url = url.rstrip("/")

    def extract(self, source: BinaryIO, kind: str) -> Iterator[ExtractedPage]:
        size = source.seek(0, os.SEEK_END)
        source.seek(0)
        request = urllib.request.Request(  # noqa: S310 (URL de la configuración, red interna)
            f"{self._url}/extract/{kind}",
            data=source,
            method="POST",
            headers={"Content-Type": "application/octet-stream", "Content-Length": str(size)},
        )
        try:
            response = urllib.request.urlopen(request, timeout=READ_TIMEOUT_SECONDS)  # noqa: S310
        except urllib.error.HTTPError as error:
            error.close()
            if error.code == 413:
                raise IngestionError(ErrorCode.FILE_TOO_LARGE) from None
            raise ExtractorUnavailableError(f"el extractor respondió {error.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise ExtractorUnavailableError(str(error)) from None
        with response:
            yield from self._pages(response)

    @staticmethod
    def _pages(lines: Iterator[bytes]) -> Iterator[ExtractedPage]:
        try:
            for line in lines:
                message = json.loads(line)
                if "page" in message:
                    yield page_from_dict(message["page"])
                elif "error" in message:
                    raise IngestionError(ErrorCode(message["error"]))
                elif "done" in message:
                    return
        except (TimeoutError, OSError) as error:
            raise ExtractorUnavailableError(str(error)) from None
        except (ValueError, KeyError, TypeError) as error:
            raise ExtractorUnavailableError(f"respuesta inválida: {error}") from None
        raise ExtractorUnavailableError("el extractor cortó antes de terminar")
