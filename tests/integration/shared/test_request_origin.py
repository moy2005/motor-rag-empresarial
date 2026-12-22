"""De dónde viene la petición: la IP no se puede inventar (ADR 0035)."""

import re

import pytest
from django.test import Client, RequestFactory
from pytest_django.fixtures import Settings

from config.asgi import UPLOAD_PATHS
from motor_rag.audit.models import AuditEvent
from motor_rag.identity.interface.asgi import _signed_in
from motor_rag.identity.models import User
from motor_rag.shared.interface.request_meta import client_ip


def test_without_a_proxy_it_is_the_connection() -> None:
    request = RequestFactory().get(
        "/", REMOTE_ADDR="198.51.100.9", HTTP_X_FORWARDED_FOR="203.0.113.7"
    )
    assert client_ip(request) == "198.51.100.9"


def test_behind_a_proxy_only_its_header_counts(settings: Settings) -> None:
    settings.CLIENT_IP_HEADER = "CF-Connecting-IP"
    request = RequestFactory().get(
        "/", HTTP_CF_CONNECTING_IP="2001:db8::1", HTTP_X_FORWARDED_FOR="203.0.113.7"
    )
    assert client_ip(request) == "2001:db8::1"
    assert client_ip(RequestFactory().get("/", HTTP_X_FORWARDED_FOR="203.0.113.7")) == ""


@pytest.mark.django_db
def test_a_made_up_address_does_not_break_the_login(client: Client, settings: Settings) -> None:
    settings.CLIENT_IP_HEADER = "CF-Connecting-IP"
    response = client.post(
        "/entrar/", {"email": "a@empresa.mx", "password": "x"}, HTTP_CF_CONNECTING_IP="basura"
    )
    assert response.status_code == 422
    assert AuditEvent.objects.get(action="identity.login_failed").ip is None


def test_only_the_two_upload_routes_take_files() -> None:
    document = "01a29ac0-8526-7107-9d6b-c1315bb098e3"
    assert UPLOAD_PATHS.fullmatch("/biblioteca/subir/")
    assert UPLOAD_PATHS.fullmatch(f"/biblioteca/{document}/version/")
    for path in ("/entrar/", "/biblioteca/", f"/biblioteca/{document}/datos/", "/x/subir/"):
        assert not re.fullmatch(UPLOAD_PATHS, path)


@pytest.mark.django_db
def test_the_big_limit_needs_a_live_session(client: Client) -> None:
    person = User.objects.create_user("ana@empresa.mx", "Ana", "Prueba-larga-2026!")
    client.force_login(person)
    key = client.session.session_key
    assert key
    assert _signed_in(key)
    client.logout()
    assert not _signed_in(key)
    assert not _signed_in("inventada")
