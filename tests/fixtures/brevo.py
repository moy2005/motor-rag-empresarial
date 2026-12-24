"""Un Brevo de mentira por HTTP: revisa la clave y guarda los correos en memoria."""

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from pydantic import SecretStr
from pytest_django.fixtures import Settings

KEY = "xkeysib-falsa"
SENDER = "docta@escuela.mx"


class FakeBrevo(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.sent: list[dict[str, Any]] = []
        self.checked = 0  # peticiones en modo de prueba, que no mandan nada
        self.answers: list[tuple[int, bytes]] = []  # lo que responde antes de volver a servir

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}"

    def fail(self, status: int, code: str = "", times: int = 1) -> None:
        body = json.dumps({"code": code, "message": "falló ana@empresa.mx"}).encode()
        self.answers += [(status, body)] * times


class Handler(BaseHTTPRequestHandler):
    server: FakeBrevo

    def do_POST(self) -> None:
        message = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.server.answers:
            self._send(*self.server.answers.pop(0))
        elif self.path != "/v3/smtp/email" or self.headers["Content-Type"] != "application/json":
            self._send(404, b"{}")
        elif self.headers["api-key"] != KEY:
            self._send(401, b'{"code": "unauthorized", "message": "Key not found"}')
        elif message["sender"]["email"] != SENDER:
            self._send(400, b'{"code": "invalid_parameter", "message": "sender"}')
        else:
            if message.get("headers", {}).get("X-Sib-Sandbox") == "drop":
                self.server.checked += 1
            else:
                self.server.sent.append(message)
            self._send(201, b'{"messageId": "<1@brevo>"}')

    def _send(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: object) -> None:
        """En silencio."""


@pytest.fixture
def brevo(settings: Settings) -> Iterator[FakeBrevo]:
    """Con el correo de Docta configurado para salir por él."""
    server = FakeBrevo()
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}).start()
    settings.EMAIL_BACKEND = "motor_rag.shared.infrastructure.brevo.BrevoEmailBackend"
    settings.BREVO_API_URL = server.url
    settings.BREVO_API_KEY = SecretStr(KEY)
    settings.BREVO_FROM_EMAIL = SENDER
    settings.BREVO_FROM_NAME = "Docta"
    yield server
    server.shutdown()
    server.server_close()
