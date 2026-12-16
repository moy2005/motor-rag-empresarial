"""Avance en vivo de la ingesta de un documento (ADR 0007). Solo traduce: quién lo ve lo decide
`document_progress`, y la base vuelve a filtrar con RLS."""

from typing import Any
from uuid import UUID

from asgiref.sync import async_to_sync
from channels.generic.websocket import WebsocketConsumer
from django.template.loader import render_to_string
from django.urls import reverse

from motor_rag.access.api import acting_as, scope_for
from motor_rag.ingestion.application.progress import document_progress
from motor_rag.ingestion.domain.jobs import JobProgress
from motor_rag.ingestion.infrastructure.live import group_for
from motor_rag.ingestion.infrastructure.repository import DjangoProgress
from motor_rag.library.api import can_see_document

# Cierres propios: sin sesión, o sin acceso al documento (igual que si no existiera).
UNAUTHENTICATED = 4401
NOT_FOUND = 4404

_jobs = DjangoProgress()


# Channels no publica tipos.
class DocumentProgressConsumer(WebsocketConsumer):  # type: ignore[misc]
    document_id: UUID
    user_id: UUID
    group: str = ""

    def connect(self) -> None:
        user = self.scope.get("user")
        if user is None or not user.is_authenticated or not isinstance(user.pk, UUID):
            self.close(code=UNAUTHENTICATED)
            return
        self.user_id = user.pk
        self.document_id = self.scope["url_route"]["kwargs"]["document_id"]
        # Primero el grupo y luego el estado: un cambio entre ambos no se pierde.
        self.group = group_for(self.document_id)
        async_to_sync(self.channel_layer.group_add)(self.group, self.channel_name)
        jobs = self._jobs()
        if jobs is None:
            self.close(code=NOT_FOUND)
            return
        self.accept()
        self._send(jobs)

    def disconnect(self, code: int) -> None:  # noqa: ARG002 (firma de Channels)
        if self.group:
            async_to_sync(self.channel_layer.group_discard)(self.group, self.channel_name)

    def receive(self, text_data: str | None = None, bytes_data: bytes | None = None) -> None:
        """El navegador no manda nada por aquí."""

    def ingestion_changed(self, event: dict[str, Any]) -> None:  # noqa: ARG002
        jobs = self._jobs()
        if jobs is None:
            self.close(code=NOT_FOUND)
            return
        self._send(jobs)

    def _jobs(self) -> list[JobProgress] | None:
        """Se consulta en cada aviso: si a la persona le quitan el acceso, deja de ver."""
        actor = scope_for(self.user_id)
        if not actor.is_active:
            return None
        with acting_as(self.user_id):
            return document_progress(actor, self.document_id, can_see=can_see_document, jobs=_jobs)

    def _send(self, jobs: list[JobProgress]) -> None:
        url = reverse("library:document", args=[self.document_id])
        self.send(
            text_data=render_to_string(
                "ingestion/_progress.html", {"jobs": jobs, "document_url": url}
            )
        )
