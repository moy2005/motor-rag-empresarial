"""La respuesta escrita, en vivo (ADR 0007 y 0023).

Manda HTML: el texto que va llegando y, al final, la respuesta con sus citas comprobadas.
Cualquier mensaje del navegador la detiene; si se cierra la página, también.
"""

import asyncio
import logging
import threading
from uuid import UUID

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.template.loader import render_to_string
from django.utils import timezone

from motor_rag.chat.api import Block, Exchange, writer, written_exchange
from motor_rag.chat.domain.conversation import STALE_AFTER
from motor_rag.chat.interface.presenter import block_views, written_context
from motor_rag.shared.domain.errors import NotFoundError

logger = logging.getLogger(__name__)

# Cierres propios: sin sesión, o respuesta ajena (igual que si no existiera).
UNAUTHENTICATED = 4401
NOT_FOUND = 4404
DONE = 1000

REFRESH_SECONDS = 0.15  # más seguido no se lee mejor y gasta red
WAIT_SECONDS = 1.0

# asyncio solo guarda referencias débiles: sin esto, una tarea podría desaparecer a la mitad.
_running: set[asyncio.Task[None]] = set()


# Channels no publica tipos.
class WrittenAnswerConsumer(AsyncWebsocketConsumer):  # type: ignore[misc]
    # No recibe avisos de otros procesos: así no se corta si Valkey se cae (ADR 0037).
    channel_layer_alias = "local"
    user_id: UUID
    message_id: UUID
    open: bool = False

    async def connect(self) -> None:
        self.stop = threading.Event()
        user = self.scope.get("user")
        if user is None or not user.is_authenticated or not isinstance(user.pk, UUID):
            await self.close(code=UNAUTHENTICATED)
            return
        self.user_id = user.pk
        self.message_id = self.scope["url_route"]["kwargs"]["message_id"]
        if await self._exchange() is None:
            await self.close(code=NOT_FOUND)
            return
        await self.accept()
        self.open = True
        # Aparte de la conexión: si se cierra la página, alcanza a guardar lo que llevaba.
        task = asyncio.create_task(self._run())
        _running.add(task)
        task.add_done_callback(_running.discard)

    async def disconnect(self, code: int) -> None:  # noqa: ARG002 (firma de Channels)
        self.open = False
        self.stop.set()

    async def receive(
        self,
        text_data: str | None = None,  # noqa: ARG002
        bytes_data: bytes | None = None,  # noqa: ARG002
    ) -> None:
        self.stop.set()

    async def _run(self) -> None:
        try:
            await self._write()
        except Exception:
            # La respuesta ya quedó guardada como fallida. Sin contenido en el registro.
            logger.exception("No se pudo escribir la respuesta %s", self.message_id)
        exchange = await self._settled()
        if exchange is not None and self.open:
            await self._send(await database_sync_to_async(self._final)(exchange))
        if self.open:
            await self.close(code=DONE)

    async def _write(self) -> None:
        writing = writer(self.user_id, self.message_id)
        if not await database_sync_to_async(writing.start)(timezone.now()):
            return
        reading = asyncio.get_running_loop().run_in_executor(None, writing.read, self.stop)
        shown: tuple[Block, ...] = ()
        while not reading.done():
            await asyncio.wait({reading}, timeout=REFRESH_SECONDS)
            blocks = writing.so_far()
            if blocks != shown and self.open:
                shown = blocks
                await self._send(
                    render_to_string(
                        "chat/_writing.html",
                        {"message_id": self.message_id, "blocks": block_views(blocks), "oob": True},
                    )
                )
        await reading
        await database_sync_to_async(writing.finish)()

    async def _settled(self) -> Exchange | None:
        """Cómo quedó. Si la escribe otra pestaña, espera a que termine."""
        deadline = asyncio.get_running_loop().time() + STALE_AFTER.total_seconds()
        while True:
            exchange = await self._exchange()
            writing = exchange is not None and exchange.written and exchange.written.in_progress
            late = asyncio.get_running_loop().time() > deadline
            if not writing or not self.open or late:
                return exchange
            await asyncio.sleep(WAIT_SECONDS)

    async def _exchange(self) -> Exchange | None:
        try:
            read = database_sync_to_async(written_exchange)
            found: tuple[UUID, Exchange] = await read(self.user_id, self.message_id)
        except NotFoundError:
            return None
        return found[1]

    def _final(self, exchange: Exchange) -> str:
        return render_to_string(
            "chat/_written.html", {**written_context(self.user_id, exchange), "oob": True}
        )

    async def _send(self, html: str) -> None:
        try:
            await self.send(text_data=html)
        except Exception:  # se cerró justo ahora; lo escrito se guarda igual
            self.open = False
