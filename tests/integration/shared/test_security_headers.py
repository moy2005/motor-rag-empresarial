"""Cabeceras de seguridad de toda la aplicación (fase 9)."""

import pytest
from django.test import Client

from motor_rag.shared.interface.middleware import CONTENT_SECURITY_POLICY

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("path", ["/entrar/", "/health/live", "/no-existe/"])
def test_every_response_has_a_strict_policy(path: str) -> None:
    response = Client().get(path)
    assert response["Content-Security-Policy"] == CONTENT_SECURITY_POLICY
    assert "camera=()" in response["Permissions-Policy"]
    assert response["Cross-Origin-Resource-Policy"] == "same-origin"
    assert response["X-Frame-Options"] == "DENY"


def test_nothing_inline_or_from_outside_is_allowed() -> None:
    directives = dict(d.split(" ", 1) for d in CONTENT_SECURITY_POLICY.split("; "))
    for name in ("script-src", "style-src", "img-src", "connect-src", "font-src"):
        assert directives[name] == "'self'"
    assert "unsafe" not in CONTENT_SECURITY_POLICY
    assert directives["frame-ancestors"] == "'none'"
    assert directives["object-src"] == "'none'"


def test_the_sign_in_page_has_nothing_inline() -> None:
    """Lo que la CSP bloquearía: scripts o estilos dentro de la página, o manejadores `on…`."""
    page = Client().get("/entrar/").content.decode()
    assert "<script>" not in page
    assert "<style" not in page
    assert " style=" not in page
    assert " onclick=" not in page
