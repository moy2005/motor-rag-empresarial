"""Corta una petición demasiado grande antes de que Django la guarde (ADR 0035).

Con ASGI, Django copia el cuerpo completo a disco antes de correr cualquier middleware: sin este
tope, alguien sin cuenta podría llenar el disco mandando archivos a la página de entrar.
"""

import re
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

type Scope = MutableMapping[str, Any]
type Message = MutableMapping[str, Any]
type Receive = Callable[[], Awaitable[Message]]
type Send = Callable[[Message], Awaitable[None]]
type App = Callable[[Any, Any, Any], Awaitable[None]]

MESSAGE = "La petición es demasiado grande.".encode()


class _TooLargeError(Exception):
    pass


class BodyLimit:
    """Tope pequeño para todo. El grande, solo en las rutas de subida y con sesión iniciada."""

    def __init__(
        self,
        app: App,
        *,
        small: int,
        large: int,
        large_paths: re.Pattern[str],
        has_session: Callable[[Scope], Awaitable[bool]],
    ) -> None:
        self.app = app
        self.small = small
        self.large = large
        self.large_paths = large_paths
        self.has_session = has_session

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = self.small
        if self.large_paths.fullmatch(scope["path"]) and await self.has_session(scope):
            limit = self.large
        if _declared(scope) > limit:
            await _refuse(send)
            return

        read, started = 0, False

        async def counted() -> Message:
            # Sin Content-Length (por trozos) solo se sabe el tamaño conforme llega.
            nonlocal read
            message = await receive()
            read += len(message.get("body", b""))
            if read > limit:
                raise _TooLargeError
            return message

        async def watched(message: Message) -> None:
            nonlocal started
            started = True
            await send(message)

        try:
            await self.app(scope, counted, watched)
        except _TooLargeError:
            if not started:
                await _refuse(send)


def _declared(scope: Scope) -> int:
    for name, value in scope["headers"]:
        if name == b"content-length":
            return int(value) if value.isdigit() and len(value) < 19 else 0
    return 0


async def _refuse(send: Send) -> None:
    headers = [
        (b"content-type", b"text/plain; charset=utf-8"),
        (b"content-length", str(len(MESSAGE)).encode()),
        (b"connection", b"close"),
    ]
    await send({"type": "http.response.start", "status": 413, "headers": headers})
    await send({"type": "http.response.body", "body": MESSAGE})
