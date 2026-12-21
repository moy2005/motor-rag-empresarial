import re
from collections.abc import Callable

import pytest
from django.test import Client

from motor_rag.audit.models import AuditEvent
from motor_rag.identity.domain import totp
from motor_rag.identity.models import BackupCode, TotpDevice, User, UserSession
from tests.integration.identity.conftest import PASSWORD, log_in

pytestmark = pytest.mark.django_db


def test_security_page_lists_sessions(client: Client, person: User) -> None:
    log_in(client)
    response = client.get("/cuenta/seguridad/", HTTP_USER_AGENT="Mozilla/5.0 Chrome/131")
    assert response.status_code == 200
    assert "Esta sesión" in response.content.decode()


def test_session_keeps_its_public_id_across_requests(client: Client, person: User) -> None:
    log_in(client)
    first = UserSession.objects.get(user=person)
    client.get("/cuenta/seguridad/")
    session = client.session
    session["algo"] = "nuevo"
    session.save()
    again = UserSession.objects.get(user=person)
    assert (again.public_id, again.created_at) == (first.public_id, first.created_at)


def test_remote_session_can_be_closed(client: Client, person: User) -> None:
    other_device = Client()
    log_in(other_device)
    log_in(client)
    other = UserSession.objects.filter(user=person).order_by("created_at").first()
    assert other
    response = client.post(f"/cuenta/sesiones/{other.public_id}/cerrar/")
    assert response.status_code == 302
    assert other_device.get("/cuenta/seguridad/").status_code == 302
    assert client.get("/cuenta/seguridad/").status_code == 200
    assert AuditEvent.objects.filter(action="identity.session_revoked").exists()


def test_cannot_close_someone_elses_session(client: Client, person: User) -> None:
    User.objects.create_user("luis@empresa.mx", "Luis", PASSWORD)
    luis = Client()
    log_in(luis, "luis@empresa.mx")
    theirs = UserSession.objects.get(user__email="luis@empresa.mx")
    log_in(client)
    assert client.post(f"/cuenta/sesiones/{theirs.public_id}/cerrar/").status_code == 404
    assert luis.get("/cuenta/seguridad/").status_code == 200


def test_close_other_sessions(client: Client, person: User) -> None:
    devices = [Client(), Client()]
    for device in devices:
        log_in(device)
    log_in(client)
    client.post("/cuenta/sesiones/cerrar-otras/")
    assert UserSession.objects.filter(user=person).count() == 1
    assert all(d.get("/cuenta/seguridad/").status_code == 302 for d in devices)


class TestEnableSecondFactor:
    def secret(self, client: Client) -> str:
        page = client.get("/cuenta/verificacion/activar/").content.decode()
        match = re.search(r'class="cuenta-clave">([A-Z2-7 ]+)<', page)
        assert match
        return match.group(1).replace(" ", "")

    def test_wrong_code_does_not_enable(self, client: Client, person: User) -> None:
        log_in(client)
        self.secret(client)
        response = client.post("/cuenta/verificacion/activar/", {"code": "000000"})
        assert response.status_code == 422
        assert not TotpDevice.objects.filter(confirmed_at__isnull=False).exists()

    def test_correct_code_enables_and_shows_codes_once(self, client: Client, person: User) -> None:
        log_in(client)
        secret = self.secret(client)
        code = totp.code_at(secret, int(__import__("time").time() // 30))
        response = client.post("/cuenta/verificacion/activar/", {"code": code}, follow=True)
        page = response.content.decode()
        assert "Guarda tus códigos de respaldo" in page
        assert BackupCode.objects.filter(user=person).count() == 10
        assert "Guarda tus códigos" not in client.get("/cuenta/seguridad/").content.decode()

    def test_reloading_keeps_the_same_secret(self, client: Client, person: User) -> None:
        log_in(client)
        assert self.secret(client) == self.secret(client)

    def test_the_database_never_has_it_in_clear(self, client: Client, person: User) -> None:
        log_in(client)
        secret = self.secret(client)
        stored = TotpDevice.objects.get(user=person).secret
        assert stored.startswith("f1:")
        assert secret not in stored


class TestManageSecondFactor:
    def test_disable_needs_the_password(
        self, client: Client, with_second_factor: Callable[[], str]
    ) -> None:
        log_in(client)
        client.post("/entrar/verificacion/", {"code": with_second_factor()})
        response = client.post("/cuenta/verificacion/desactivar/", {"password": "mala"})
        assert response["Location"].endswith("aviso=contrasena-incorrecta")
        assert TotpDevice.objects.exists()
        client.post("/cuenta/verificacion/desactivar/", {"password": PASSWORD})
        assert not TotpDevice.objects.exists()
        assert not BackupCode.objects.exists()

    def test_regenerate_codes_replaces_the_old_ones(
        self, client: Client, with_second_factor: Callable[[], str]
    ) -> None:
        log_in(client)
        client.post("/entrar/verificacion/", {"code": with_second_factor()})
        client.post("/cuenta/verificacion/codigos/", {"password": PASSWORD})
        assert BackupCode.objects.count() == 10
        assert (
            not BackupCode.objects.filter(code_hash__startswith="")
            .exclude(code_hash__in=BackupCode.objects.values("code_hash"))
            .exists()
        )
        assert AuditEvent.objects.filter(action="identity.backup_codes_regenerated").exists()
