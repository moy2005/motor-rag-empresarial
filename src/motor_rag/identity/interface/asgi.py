"""Lo que el servidor necesita saber de la sesión antes de llegar a Django."""

from collections.abc import MutableMapping
from http.cookies import CookieError, SimpleCookie
from typing import Any

from channels.db import database_sync_to_async
from django.conf import settings
from django.contrib.auth import SESSION_KEY
from django.db import DatabaseError, InterfaceError

from motor_rag.identity.infrastructure.sessions import SessionStore


async def has_session(scope: MutableMapping[str, Any]) -> bool:
    """Si trae una sesión iniciada y vigente. Los permisos los revisa la vista."""
    raw = b"; ".join(value for name, value in scope["headers"] if name == b"cookie")
    try:
        cookie = SimpleCookie(raw.decode("latin1")).get(settings.SESSION_COOKIE_NAME)
    except CookieError:
        return False
    if cookie is None or not cookie.value:
        return False
    try:
        return bool(await database_sync_to_async(_signed_in)(cookie.value))
    except (DatabaseError, InterfaceError):
        # Sin la base no se sabe: se trata como sin sesión y Django muestra su página de falla.
        return False


def _signed_in(key: str) -> bool:
    return SESSION_KEY in SessionStore(key)
