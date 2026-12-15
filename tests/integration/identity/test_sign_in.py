from collections.abc import Callable

import pytest
from django.test import Client

from motor_rag.audit.models import AuditEvent
from motor_rag.identity.models import User, UserSession
from tests.integration.identity.conftest import PASSWORD, log_in

pytestmark = pytest.mark.django_db


def actions() -> list[str]:
    return list(AuditEvent.objects.order_by("id").values_list("action", flat=True))


def test_login_page_renders(client: Client) -> None:
    response = client.get("/entrar/")
    assert response.status_code == 200
    assert "no-store" in response["Cache-Control"] or "no-cache" in response["Cache-Control"]


def test_correct_password_opens_a_session(client: Client, person: User) -> None:
    response = client.post("/entrar/", {"email": "ANA@empresa.mx", "password": PASSWORD})
    assert response.status_code == 302
    assert response["Location"] == "/cuenta/seguridad/"
    session = UserSession.objects.get()
    assert session.user_id == person.id
    assert session.ip == "127.0.0.1"
    assert actions() == ["identity.login_succeeded"]


def test_wrong_password_gives_the_same_message_as_unknown_email(
    client: Client, person: User
) -> None:
    wrong = client.post("/entrar/", {"email": "ana@empresa.mx", "password": "otra"})
    unknown = client.post("/entrar/", {"email": "nadie@empresa.mx", "password": "otra"})
    assert wrong.status_code == unknown.status_code == 422
    message = "El correo o la contraseña no son correctos."
    assert message in wrong.content.decode()
    assert message in unknown.content.decode()
    assert not UserSession.objects.filter(user__isnull=False).exists()


def test_account_is_blocked_after_five_failures(client: Client, person: User) -> None:
    for _ in range(5):
        client.post("/entrar/", {"email": "ana@empresa.mx", "password": "otra"})
    response = client.post("/entrar/", {"email": "ana@empresa.mx", "password": PASSWORD})
    assert response.status_code == 429
    assert "Demasiados intentos" in response.content.decode()
    assert actions()[-1] == "identity.login_blocked"


def test_unknown_email_is_blocked_the_same_way(client: Client) -> None:
    for _ in range(5):
        client.post("/entrar/", {"email": "nadie@empresa.mx", "password": "otra"})
    response = client.post("/entrar/", {"email": "nadie@empresa.mx", "password": "otra"})
    assert response.status_code == 429


def test_ip_is_blocked_after_twenty_failures(client: Client, person: User) -> None:
    for number in range(20):
        client.post("/entrar/", {"email": f"persona{number}@empresa.mx", "password": "x"})
    response = client.post("/entrar/", {"email": "ana@empresa.mx", "password": PASSWORD})
    assert response.status_code == 429


def test_inactive_account_cannot_log_in(client: Client, person: User) -> None:
    person.is_active = False
    person.save()
    response = client.post("/entrar/", {"email": "ana@empresa.mx", "password": PASSWORD})
    assert response.status_code == 422


def test_next_only_allows_local_addresses(client: Client, person: User) -> None:
    data = {"email": "ana@empresa.mx", "password": PASSWORD, "next": "https://malo.example/"}
    response = client.post("/entrar/", data)
    assert response["Location"] == "/cuenta/seguridad/"


def test_logout_closes_the_session(client: Client, person: User) -> None:
    log_in(client)
    response = client.post("/salir/")
    assert response.status_code == 302
    assert not UserSession.objects.filter(user=person).exists()
    assert client.get("/cuenta/seguridad/").status_code == 302
    assert actions()[-1] == "identity.logout"


def test_logout_requires_post(client: Client, person: User) -> None:
    log_in(client)
    assert client.get("/salir/").status_code == 405


def test_account_pages_require_login(client: Client) -> None:
    response = client.get("/cuenta/seguridad/")
    assert response.status_code == 302
    assert response["Location"].startswith("/entrar/?next=")


class TestSecondFactor:
    def test_password_alone_does_not_open_a_session(
        self, client: Client, with_second_factor: Callable[[], str]
    ) -> None:
        response = client.post("/entrar/", {"email": "ana@empresa.mx", "password": PASSWORD})
        assert response["Location"] == "/entrar/verificacion/"
        assert client.get("/cuenta/seguridad/").status_code == 302

    def test_app_code_completes_the_login(
        self, client: Client, with_second_factor: Callable[[], str]
    ) -> None:
        log_in(client)
        response = client.post("/entrar/verificacion/", {"code": with_second_factor()})
        assert response["Location"] == "/cuenta/seguridad/"
        assert client.get("/cuenta/seguridad/").status_code == 200
        assert AuditEvent.objects.filter(metadata__method="totp").exists()

    def test_app_code_cannot_be_used_twice(
        self, client: Client, with_second_factor: Callable[[], str]
    ) -> None:
        code = with_second_factor()
        log_in(client)
        client.post("/entrar/verificacion/", {"code": code})
        other = Client()
        log_in(other)
        response = other.post("/entrar/verificacion/", {"code": code})
        assert response.status_code == 422

    def test_backup_code_works_once(
        self, client: Client, with_second_factor: Callable[[], str]
    ) -> None:
        log_in(client)
        response = client.post("/entrar/verificacion/", {"code": "ABCDE FGHJK"})
        assert response.status_code == 302
        other = Client()
        log_in(other)
        assert other.post("/entrar/verificacion/", {"code": "abcde-fghjk"}).status_code == 422

    def test_wrong_codes_are_limited(
        self, client: Client, with_second_factor: Callable[[], str]
    ) -> None:
        log_in(client)
        for _ in range(5):
            client.post("/entrar/verificacion/", {"code": "000000"})
        response = client.post("/entrar/verificacion/", {"code": with_second_factor()})
        assert response.status_code == 429

    def test_verification_page_needs_a_password_first(self, client: Client) -> None:
        response = client.get("/entrar/verificacion/")
        assert response["Location"] == "/entrar/"
