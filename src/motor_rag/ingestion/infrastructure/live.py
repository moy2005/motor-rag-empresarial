"""Aviso en vivo de que cambió el avance de un documento (ADR 0007).

El aviso no lleva datos: cada conexión vuelve a consultar con los permisos de su persona.
Se manda al confirmar la transacción; si la capa de canales falla, la ingesta sigue igual.
"""

import logging
from functools import partial
from uuid import UUID

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction

from motor_rag.ingestion.infrastructure.models import IngestionJob

logger = logging.getLogger(__name__)

EVENT = "ingestion.changed"


def group_for(document_id: UUID) -> str:
    return f"ingestion.document.{document_id}"


def announce(job_ids: list[UUID]) -> None:
    """Corre dentro de la transacción del worker, que ve todas las versiones."""
    documents = set(
        IngestionJob.objects.filter(id__in=job_ids).values_list("version__document_id", flat=True)
    )
    for document_id in documents:
        transaction.on_commit(partial(_send, document_id))


def _send(document_id: UUID) -> None:
    layer = get_channel_layer()
    if layer is None:
        return
    try:
        async_to_sync(layer.group_send)(group_for(document_id), {"type": EVENT})
    except Exception:
        logger.warning("No se pudo avisar el avance de la ingesta", exc_info=True)
