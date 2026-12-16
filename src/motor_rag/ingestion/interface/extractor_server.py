"""Servidor del extractor aislado (ADR 0017). Corre en su propio contenedor, sin red hacia
afuera ni base de datos: recibe un archivo y devuelve sus páginas, una por línea de JSON.

POST /extract/<pdf|docx|markdown>  cuerpo: el archivo
  200, application/x-ndjson:  {"page": {...}} por página y al final {"done": n}
                              o {"error": "<código>"} si el archivo no se pudo leer.
  413 si pasa del tope, 503 si ya hay demasiados archivos en proceso.
POST /pages/pdf  cuerpo: el PDF. Para la revisión al subir: la web no abre PDF.
  200, application/json:  {"pages": n} o {"error": "encrypted" | "corrupt"}.
GET /health  200 con las herramientas disponibles.

Uso: python -m motor_rag.ingestion.interface.extractor_server
"""

import io
import json
import os
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import ClassVar

import pypdfium2

from motor_rag.ingestion.domain.jobs import IngestionError
from motor_rag.ingestion.domain.pages import page_to_dict
from motor_rag.ingestion.infrastructure.extractors import LocalExtractor

KINDS = frozenset({"pdf", "docx", "markdown"})
MAX_BYTES = int(os.environ.get("EXTRACTOR_MAX_BYTES", str(200 * 1024 * 1024)))
# Archivos a la vez. LibreOffice y Tesseract usan mucha memoria: el resto espera y reintenta.
CONCURRENCY = int(os.environ.get("EXTRACTOR_CONCURRENCY", "2"))
PDFIUM_PASSWORD_ERROR = 4


def count_pages(data: bytes) -> dict[str, object]:
    try:
        document = pypdfium2.PdfDocument(data)
    except pypdfium2.PdfiumError as error:
        encrypted = getattr(error, "err_code", None) == PDFIUM_PASSWORD_ERROR
        return {"error": "encrypted" if encrypted else "corrupt"}
    try:
        return {"pages": len(document)}
    finally:
        document.close()


class ExtractorHandler(BaseHTTPRequestHandler):
    extractor: ClassVar[LocalExtractor]
    slots: ClassVar[threading.BoundedSemaphore]
    server_version = "extractor"
    sys_version = ""

    def do_GET(self) -> None:
        if self.path != "/health":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        body = {"office": self.extractor.has_office, "ocr": self.extractor.has_ocr}
        self._send(HTTPStatus.OK, "application/json", json.dumps(body).encode())

    def do_POST(self) -> None:
        kind = self.path.removeprefix("/extract/")
        counting = self.path == "/pages/pdf"
        if not counting and (not self.path.startswith("/extract/") or kind not in KINDS):
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self.send_error(HTTPStatus.LENGTH_REQUIRED)
            return
        if not 0 < length <= MAX_BYTES:
            self.send_error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            return
        if not self.slots.acquire(blocking=False):
            self.send_error(HTTPStatus.SERVICE_UNAVAILABLE)
            return
        try:
            data = self.rfile.read(length)
            if counting:
                body = json.dumps(count_pages(data)).encode()
                self._send(HTTPStatus.OK, "application/json", body)
                return
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            self._stream(data, kind)
        finally:
            self.slots.release()

    def _stream(self, data: bytes, kind: str) -> None:
        count = 0
        try:
            for page in self.extractor.extract(io.BytesIO(data), kind):
                self._line({"page": page_to_dict(page)})
                count += 1
        except IngestionError as error:
            self._line({"error": error.error_code.value})
            return
        self._line({"done": count})

    def _line(self, value: object) -> None:
        self.wfile.write(json.dumps(value, ensure_ascii=False).encode() + b"\n")
        self.wfile.flush()

    def _send(self, status: HTTPStatus, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:  # noqa: ARG002
        """Sin nombres de archivo ni contenido en el registro: solo método, ruta y estado. La
        revisión de salud, cada pocos segundos, no se registra."""
        if self.path == "/health":
            return
        print(f"{self.command} {self.path} {args[1] if len(args) > 1 else ''}", flush=True)  # noqa: T201


def server(
    extractor: LocalExtractor,
    host: str = "0.0.0.0",  # noqa: S104 (solo escucha en la red interna del extractor)
    port: int = 8001,
) -> ThreadingHTTPServer:
    handler = type(
        "Handler",
        (ExtractorHandler,),
        {"extractor": extractor, "slots": threading.BoundedSemaphore(CONCURRENCY)},
    )
    return ThreadingHTTPServer((host, port), handler)


def main() -> None:
    extractor = LocalExtractor.with_installed_tools()
    print(f"Extractor listo: office={extractor.has_office} ocr={extractor.has_ocr}", flush=True)  # noqa: T201
    server(extractor, port=int(os.environ.get("EXTRACTOR_PORT", "8001"))).serve_forever()


if __name__ == "__main__":
    main()
