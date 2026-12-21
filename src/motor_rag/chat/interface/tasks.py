"""Tareas de Celery del chat. Solo traducen: la lógica está en `application/retention.py`."""

import logging

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from motor_rag.chat.application.retention import purge_expired
from motor_rag.chat.infrastructure.retention import DjangoRetention
from motor_rag.shared.infrastructure.worker_role import as_worker

logger = logging.getLogger(__name__)


@shared_task(name="chat.purge_expired")
def purge() -> int:
    """Borra las conversaciones vencidas (ADR 0030). Solo cifras en el registro."""
    deleted = purge_expired(
        DjangoRetention(), timezone.now(), settings.CHAT_RETENTION_DAYS, worker=as_worker
    )
    logger.info("chat.purge_expired", extra={"deleted": deleted})
    return deleted
