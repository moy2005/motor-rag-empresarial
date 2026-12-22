"""Lo que el panel de operación necesita de la ingesta: solo cifras (ADR 0029)."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from celery import current_app
from django.conf import settings
from django.db import connection

from motor_rag.access.api import acting_as
from motor_rag.ingestion.domain.jobs import LOST_AFTER, ErrorCode, Stage

QUEUES = ("ingestion", "default")


@dataclass(frozen=True, slots=True)
class OpenJobs:
    stage: Stage
    jobs: int
    oldest: datetime
    stalled: int  # su plazo venció o su mensaje se perdió; la recuperación los retoma


@dataclass(frozen=True, slots=True)
class Failures:
    code: ErrorCode
    failed: int  # trabajos que fallaron por esta causa en el periodo
    # Versiones que siguen fallidas, de cuando sean: nadie las reintentó ni las reemplazó.
    unresolved: int
    latest: datetime


@dataclass(frozen=True, slots=True)
class QueueStatus:
    waiting: dict[str, int] | None  # mensajes por cola; None si no se pudo leer
    workers: int | None  # workers que respondieron; None si no se pudo preguntar


def open_jobs(user_id: UUID) -> list[OpenJobs]:
    """Vacío si `user_id` no administra la plataforma: la base aplica la regla por su cuenta."""
    lost_after = LOST_AFTER.total_seconds()
    rows = _call(
        "SELECT * FROM ingestion_open_jobs(make_interval(secs => %s))", user_id, lost_after
    )
    return [
        OpenJobs(Stage(stage), int(n), oldest, int(stalled)) for stage, n, oldest, stalled in rows
    ]


def failures(user_id: UUID, since: datetime) -> list[Failures]:
    """Vacío si `user_id` no administra la plataforma."""
    rows = _call("SELECT * FROM ingestion_failures(%s)", user_id, since)
    return [
        Failures(ErrorCode(code), int(failed), int(unresolved), latest)
        for code, failed, unresolved, latest in rows
    ]


def _call(sql: str, user_id: UUID, value: datetime | float) -> list[tuple[Any, ...]]:
    with acting_as(user_id), connection.cursor() as cursor:
        cursor.execute(sql, [value])
        return list(cursor.fetchall())


def queue_status() -> QueueStatus:
    """Cuántos mensajes esperan en Valkey y cuántos workers responden. No bloquea más de un
    segundo; si algo no responde, lo dice en vez de fallar."""
    waiting = _waiting()
    # Sin Valkey no hay a quién preguntarle: Celery tardaría varios segundos en rendirse.
    return QueueStatus(waiting, None if waiting is None else _workers())


def _waiting() -> dict[str, int] | None:
    url = settings.CELERY_BROKER_URL
    if not url.startswith(("redis://", "rediss://")):
        return None
    import redis

    try:
        client = redis.Redis.from_url(url, socket_timeout=1, socket_connect_timeout=1)
        return {queue: int(client.llen(queue)) for queue in QUEUES}
    except (redis.RedisError, OSError):
        return None


def _workers() -> int | None:
    if not settings.CELERY_BROKER_URL.startswith(("redis://", "rediss://")):
        return None
    try:
        return len(current_app.control.ping(timeout=1.0) or [])
    except Exception:
        return None
