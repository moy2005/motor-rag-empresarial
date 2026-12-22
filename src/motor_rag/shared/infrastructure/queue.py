"""Mandar tareas a la cola sin que una caída de Valkey detenga a la persona (ADR 0037)."""

import structlog
from celery import current_app
from django.conf import settings
from kombu.exceptions import OperationalError
from redis import Redis, RedisError

from motor_rag.shared.domain.errors import QueueDownError

logger = structlog.get_logger(__name__)
SECONDS = 1


def responds() -> bool:
    """Si Valkey contesta. Tarda un segundo como mucho, más lo que tarde el DNS."""
    url = settings.CELERY_BROKER_URL
    if not url.startswith(("redis://", "rediss://")):
        return True
    try:
        with Redis.from_url(url, socket_timeout=SECONDS, socket_connect_timeout=SECONDS) as client:
            return bool(client.ping())
    except (RedisError, OSError):
        return False


def require() -> None:
    """Para lo que nadie volvería a mandar si se pierde: mejor avisar antes de empezar."""
    if not responds():
        raise QueueDownError


def send(task: str, *args: str) -> bool:
    """False si no se pudo mandar. Corre después de confirmar la transacción: lo guardado ya
    está guardado, así que una falla aquí no debe verse como un error de la persona."""
    # Celery reintenta la conexión varias veces antes de rendirse: se pregunta primero.
    if responds():
        try:
            current_app.send_task(task, args=list(args), retry=False)
        except (OperationalError, RedisError, OSError):
            logger.warning("task_not_sent", task=task, exc_info=True)
            return False
        return True
    logger.warning("task_not_sent", task=task)
    return False
