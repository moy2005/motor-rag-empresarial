"""El tope de tamaño se aplica antes de que Django guarde nada (ADR 0035)."""

import asyncio
import re
from typing import Any

import pytest

from motor_rag.shared.interface.body_limit import BodyLimit

UPLOAD = re.compile(r"/subir/")


class Run:
    def __init__(self) -> None:
        self.status = 0
        self.saved = 0

    async def app(self, _scope: Any, receive: Any, send: Any) -> None:
        """Como Django: primero guarda todo el cuerpo y después responde."""
        while True:
            message = await receive()
            self.saved += len(message["body"])
            if not message["more_body"]:
                break
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    def __call__(
        self, chunks: list[int], *, path: str = "/", session: bool = False, declared: str = ""
    ) -> "Run":
        async def has_session(_scope: Any) -> bool:
            return session

        pending = [
            {"type": "http.request", "body": b"x" * size, "more_body": i < len(chunks) - 1}
            for i, size in enumerate(chunks)
        ]

        async def receive() -> Any:
            return pending.pop(0)

        async def send(message: Any) -> None:
            self.status = message.get("status", self.status)

        limited = BodyLimit(
            self.app, small=10, large=100, large_paths=UPLOAD, has_session=has_session
        )
        headers = [(b"content-length", declared.encode())] if declared else []
        asyncio.run(limited({"type": "http", "path": path, "headers": headers}, receive, send))
        return self


def test_a_normal_request_passes() -> None:
    run = Run()([5, 5])
    assert (run.status, run.saved) == (200, 10)


def test_a_declared_size_is_refused_without_reading() -> None:
    run = Run()([11], declared="11")
    assert (run.status, run.saved) == (413, 0)


@pytest.mark.parametrize("declared", ["", "3", "no-es-numero"])
def test_the_real_size_is_what_counts(declared: str) -> None:
    run = Run()([8, 8, 8], declared=declared)
    assert run.status == 413
    assert run.saved <= 10


@pytest.mark.parametrize(
    ("path", "session", "status"),
    [("/subir/", True, 200), ("/subir/", False, 413), ("/entrar/", True, 413)],
)
def test_only_uploads_with_a_session_get_the_big_limit(
    path: str, session: bool, status: int
) -> None:
    assert Run()([50], path=path, session=session).status == status


def test_even_uploads_have_a_limit() -> None:
    assert Run()([60, 60], path="/subir/", session=True).status == 413
