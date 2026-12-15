"""Salud del servicio. `live`: el proceso responde. `ready`: puede atender peticiones."""

import time

import redis
import structlog
from django.conf import settings
from django.db import connection
from django.http import HttpRequest, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

logger = structlog.get_logger(__name__)


@require_GET
@never_cache
def live(_request: HttpRequest) -> JsonResponse:
    return JsonResponse({"status": "ok"})


def _check_database() -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")


def _check_redis() -> None:
    url = settings.CELERY_BROKER_URL
    if url.startswith(("redis://", "rediss://")):
        redis.Redis.from_url(url, socket_timeout=2).ping()


@require_GET
@never_cache
def ready(_request: HttpRequest) -> JsonResponse:
    checks: dict[str, str] = {}
    for name, check in (("database", _check_database), ("redis", _check_redis)):
        start = time.perf_counter()
        try:
            check()
        except Exception:
            logger.warning("health_check_failed", check=name, exc_info=True)
            checks[name] = "error"
        else:
            checks[name] = f"ok ({(time.perf_counter() - start) * 1000:.0f} ms)"
    healthy = all(value.startswith("ok") for value in checks.values())
    return JsonResponse(
        {"status": "ok" if healthy else "error", "checks": checks},
        status=200 if healthy else 503,
    )
