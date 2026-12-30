"""Salud del servicio. `live`: el proceso responde y dice su versión. `ready`: puede atender.

Sin Valkey se puede leer, buscar y preguntar: `ready` lo dice, pero no saca al servicio (ADR 0037).
"""

import time

import structlog
from django.conf import settings
from django.db import connection
from django.http import HttpRequest, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from motor_rag.shared.infrastructure import queue

logger = structlog.get_logger(__name__)


@require_GET
@never_cache
def live(_request: HttpRequest) -> JsonResponse:
    version = {"version": settings.VERSION} if settings.VERSION else {}
    return JsonResponse({"status": "ok", **version})


def _check_database() -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")


def _check_redis() -> None:
    queue.require()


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
    if checks["database"] == "error":
        return JsonResponse({"status": "error", "checks": checks}, status=503)
    status = "degraded" if checks["redis"] == "error" else "ok"
    return JsonResponse({"status": status, "checks": checks})
