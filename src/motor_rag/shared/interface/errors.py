"""Páginas de error (ADR 0037). No usan la base, la sesión ni los procesadores de contexto:
tienen que verse justo cuando algo de eso falla."""

import sys

from django.conf import settings
from django.db import InterfaceError, OperationalError
from django.http import HttpRequest, HttpResponse
from django.template.loader import render_to_string

RETRY_SECONDS = 30


def _page(request: HttpRequest, status: int, title: str, text: str) -> HttpResponse:
    context = {
        "product_name": settings.PRODUCT_DISPLAY_NAME,
        "title": title,
        "text": text,
        "request_id": getattr(request, "request_id", "") if status >= 500 else "",
        "again": status >= 500 and request.method == "GET",
    }
    response = HttpResponse(render_to_string("error.html", context), status=status)
    response["Cache-Control"] = "no-store"
    return response


def not_found(request: HttpRequest, exception: Exception) -> HttpResponse:  # noqa: ARG001
    return _page(
        request,
        404,
        "No encontramos esta página",
        "Puede que la dirección esté mal, que ya no exista o que no tengas acceso.",
    )


def forbidden(request: HttpRequest, exception: Exception) -> HttpResponse:  # noqa: ARG001
    return _page(request, 403, "No puedes hacer esto", "Tu cuenta no tiene permiso.")


def server_error(request: HttpRequest) -> HttpResponse:
    if isinstance(sys.exc_info()[1], OperationalError | InterfaceError):
        response = _page(
            request,
            503,
            f"{settings.PRODUCT_DISPLAY_NAME} no está disponible por ahora",
            "La base de datos no responde. Lo que ya guardaste sigue ahí. "
            "Vuelve a intentarlo en un minuto.",
        )
        response["Retry-After"] = str(RETRY_SECONDS)
        return response
    return _page(
        request,
        500,
        "Algo falló de nuestro lado",
        "Vuelve a intentarlo. Si sigue igual, avisa a quien administra la plataforma.",
    )
