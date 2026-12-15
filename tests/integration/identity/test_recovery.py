import re

import pytest
from django.core import mail
from django.test import Client

from motor_rag.audit.models import AuditEvent
from motor_rag.identity.models import User, UserSession
from tests.integration.identity.conftest import PASSWORD, log_in

pytestmark = pytest.mark.django_db
NEW_PASSWORD = "Otra-clave-segura-2027"


def without_csrf(page: bytes) -> bytes:
    return re.sub(rb"[A-Za-z0-9]{64}", b"", page)


def reset_path() -> str:
    match = re.search(r"http://testserver(/recuperar/\S+/)", str(mail.outbox[-1].body))
    assert match
    return match.group(1)


def test_known_and_unknown_emails_get_the_same_page(client: Client, person: User) -> None:
    known = client.post("/recuperar/", {"email": "ana@empresa.mx"})
    unknown = client.post("/recuperar/", {"email": "nadie@empresa.mx"})
    assert known.status_code == unknown.status_code == 200
    assert without_csrf(known.content) == without_csrf(unknown.content)
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["ana@empresa.mx"]
    assert "Docta" in mail.outbox[0].subject


def test_reset_link_changes_the_password_and_closes_sessions(client: Client, person: User) -> None:
    other_device = Client()
    log_in(other_device)
    client.post("/recuperar/", {"email": "ana@empresa.mx"})
    path = reset_path()
    response = client.post(path, {"password1": NEW_PASSWORD, "password2": NEW_PASSWORD})
    assert response.status_code == 200
    person.refresh_from_db()
    assert person.check_password(NEW_PASSWORD)
    assert not UserSession.objects.filter(user=person).exists()
    assert other_device.get("/cuenta/seguridad/").status_code == 302
    assert AuditEvent.objects.filter(action="identity.password_reset_completed").exists()


def test_reset_link_works_only_once(client: Client, person: User) -> None:
    client.post("/recuperar/", {"email": "ana@empresa.mx"})
    path = reset_path()
    client.post(path, {"password1": NEW_PASSWORD, "password2": NEW_PASSWORD})
    assert client.get(path).status_code == 404


def test_reset_rejects_weak_passwords(client: Client, person: User) -> None:
    client.post("/recuperar/", {"email": "ana@empresa.mx"})
    response = client.post(reset_path(), {"password1": "12345678", "password2": "12345678"})
    assert response.status_code == 422
    person.refresh_from_db()
    assert person.check_password(PASSWORD)


def test_tampered_link_is_rejected(client: Client, person: User) -> None:
    assert client.get("/recuperar/abc/def-123/").status_code == 404


def test_reset_emails_are_limited(client: Client, person: User) -> None:
    for _ in range(5):
        client.post("/recuperar/", {"email": "ana@empresa.mx"})
    assert len(mail.outbox) == 3


def test_change_password_keeps_this_session_and_closes_others(client: Client, person: User) -> None:
    other_device = Client()
    log_in(other_device)
    log_in(client)
    data = {"current": PASSWORD, "password1": NEW_PASSWORD, "password2": NEW_PASSWORD}
    response = client.post("/cuenta/contrasena/", data)
    assert response.status_code == 302
    assert client.get("/cuenta/seguridad/").status_code == 200
    assert other_device.get("/cuenta/seguridad/").status_code == 302


def test_change_password_needs_the_current_one(client: Client, person: User) -> None:
    log_in(client)
    data = {"current": "mala", "password1": NEW_PASSWORD, "password2": NEW_PASSWORD}
    response = client.post("/cuenta/contrasena/", data)
    assert response.status_code == 422
    assert "La contraseña actual no es correcta." in response.content.decode()
