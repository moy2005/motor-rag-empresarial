"""Datos de la petición que se guardan en la bitácora y en las sesiones."""

import ipaddress

from django.conf import settings
from django.http import HttpRequest


def client_ip(request: HttpRequest) -> str:
    """IP de quien hace la petición, o vacío si no se sabe.

    Detrás de un proxy, la conexión viene del proxy: la IP llega en un encabezado que él escribe
    (`CLIENT_IP_HEADER`). Nunca se usa X-Forwarded-For: su primer valor lo pone quien quiera, y
    serviría para saltarse el límite de intentos y ensuciar la bitácora (ADR 0035).
    """
    header = str(settings.CLIENT_IP_HEADER)
    found = request.headers.get(header, "") if header else request.META.get("REMOTE_ADDR") or ""
    try:
        return str(ipaddress.ip_address(str(found).strip()))
    except ValueError:
        return ""


def user_agent(request: HttpRequest) -> str:
    return str(request.META.get("HTTP_USER_AGENT") or "")[:200]
