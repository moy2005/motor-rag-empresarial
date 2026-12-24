"""Un Cloudinary de mentira por HTTP: revisa las firmas como el real y guarda en memoria."""

import hashlib
import json
import re
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

import pytest

CLOUD, KEY, SECRET = "Nube-1", "123456", "secreto-falso"
URL = f"cloudinary://{KEY}:{SECRET}@{CLOUD}"


class FakeCloudinary(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.files: dict[str, bytes] = {}
        self.requests: list[str] = []
        self.status = 0  # distinto de 0: responde siempre eso

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}"


class Handler(BaseHTTPRequestHandler):
    server: FakeCloudinary

    def do_GET(self) -> None:
        parts = urlsplit(self.path)
        self._handle(parts.path, dict(parse_qsl(parts.query)), b"")

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["Content-Length"]))
        content_type = self.headers["Content-Type"]
        if not content_type.startswith("multipart/"):
            self._handle(self.path, dict(parse_qsl(body.decode())), b"")
            return
        fields, file = {}, b""
        for part in body.split(b"--" + content_type.partition("boundary=")[2].encode())[1:-1]:
            head, _, value = part.partition(b"\r\n\r\n")
            found = re.search(rb'name="(\w+)"', head)
            assert found
            if found[1] == b"file":
                file = value.removesuffix(b"\r\n")
            else:
                fields[found[1].decode()] = value.removesuffix(b"\r\n").decode()
        self._handle(self.path, fields, file)

    def _handle(self, path: str, fields: dict[str, str], file: bytes) -> None:
        action = path.removeprefix(f"/v1_1/{CLOUD}/raw/")
        self.server.requests.append(action)
        signature, key = fields.pop("signature", ""), fields.pop("api_key", "")
        text = "&".join(f"{k}={fields[k]}" for k in sorted(fields)) + SECRET
        if self.server.status:
            self._send(self.server.status, b"{}")
        elif key != KEY or signature != hashlib.sha256(text.encode()).hexdigest():
            self._send(401, b"{}")
        elif fields["type"] != "authenticated":
            self._send(404, b"{}")
        else:
            self._act(action, fields["public_id"], file)

    def _act(self, action: str, name: str, file: bytes) -> None:
        files = self.server.files
        if action == "upload":
            files[name] = file
            self._send(200, json.dumps({"bytes": len(file), "type": "authenticated"}).encode())
        elif action == "destroy":
            found = files.pop(name, None) is not None
            self._send(200, json.dumps({"result": "ok" if found else "not found"}).encode())
        elif action == "download" and name in files:
            self._send(200, files[name])
        else:
            self._send(404, b"{}")

    def _send(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: object) -> None:
        """En silencio."""


@pytest.fixture
def cloudinary() -> Iterator[FakeCloudinary]:
    server = FakeCloudinary()
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}).start()
    yield server
    server.shutdown()
    server.server_close()
