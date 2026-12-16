"""Avisos que la biblioteca da a otros módulos sin conocerlos (ADR 0015)."""

from uuid import UUID

from django.dispatch import Signal

# Se envía dentro de la transacción que crea la versión. Argumentos: version_id, requested_by.
ingestion_requested = Signal()


class SignalQueue:
    """`IngestionQueue` que avisa por señal; la ingesta la escucha y crea el trabajo."""

    def request(self, version_id: UUID, requested_by: UUID) -> None:
        ingestion_requested.send(
            sender=SignalQueue, version_id=version_id, requested_by=requested_by
        )
