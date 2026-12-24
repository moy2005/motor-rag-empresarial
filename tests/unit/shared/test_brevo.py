"""El adaptador de Brevo contra un servidor de mentira (ADR 0041)."""

import socket
from io import StringIO

import pytest
from django.core.mail import send_mail
from django.core.management import CommandError, call_command
from pydantic import SecretStr, ValidationError
from pytest_django.fixtures import Settings

from config.settings.env import Env
from motor_rag.shared.infrastructure.brevo import (
    Account,
    BrevoClient,
    MailDownError,
    MailRejectedError,
)
from tests.fixtures.brevo import KEY, SENDER, FakeBrevo


def send(to: str = "ana@empresa.mx") -> int:
    return send_mail("Asunto con ñ", "Hola, Ana:\n\nhttps://docta.mx/x/", None, [to])


def test_sends_plain_text_with_the_verified_sender(brevo: FakeBrevo) -> None:
    assert send() == 1
    assert brevo.sent == [
        {
            "sender": {"email": SENDER, "name": "Docta"},
            "to": [{"email": "ana@empresa.mx", "contactPixelTrackingConsent": False}],
            "subject": "Asunto con ñ",
            "textContent": "Hola, Ana:\n\nhttps://docta.mx/x/",
        }
    ]


def test_without_a_name_uses_the_product(brevo: FakeBrevo, settings: Settings) -> None:
    settings.BREVO_FROM_NAME = ""
    send()
    assert brevo.sent[0]["sender"]["name"] == "Docta"


@pytest.mark.parametrize(
    "to",
    ["ana@ejemplo.test", "ana@example.com", "ana@a.example.org", "ana@x.INVALID", "a@docta.local"],
)
def test_made_up_addresses_never_leave(brevo: FakeBrevo, to: str) -> None:
    assert send(to) == 0
    assert brevo.sent == []


@pytest.mark.parametrize("to", ["ana@latest.mx", "ana@miexample.com", "test@empresa.mx"])
def test_similar_addresses_do(brevo: FakeBrevo, to: str) -> None:
    assert send(to) == 1


@pytest.mark.parametrize("status", [429, 500, 503])
def test_a_passing_failure_can_be_retried(brevo: FakeBrevo, status: int) -> None:
    brevo.fail(status)
    with pytest.raises(MailDownError):
        send()


@pytest.mark.parametrize(
    ("status", "code"), [(400, "invalid_parameter"), (402, "not_enough_credits")]
)
def test_a_rejection_says_why_without_the_address(brevo: FakeBrevo, status: int, code: str) -> None:
    brevo.fail(status, code)
    with pytest.raises(MailRejectedError) as caught:
        send()
    assert (caught.value.status, caught.value.code) == (status, code)
    assert "ana" not in str(caught.value)
    assert not isinstance(caught.value, OSError)


@pytest.mark.parametrize("body", [b"", b"<html>", b"[]", b'{"code": "ana@empresa.mx"}'])
def test_a_strange_rejection_does_not_leak(brevo: FakeBrevo, body: bytes) -> None:
    brevo.answers = [(400, body)]
    with pytest.raises(MailRejectedError) as caught:
        send()
    assert caught.value.code == "sin_codigo"


def test_nobody_answers() -> None:
    with socket.socket() as silent:
        silent.bind(("127.0.0.1", 0))
        silent.listen()
        client = BrevoClient(
            Account(KEY, SENDER, "Docta"),
            api=f"http://127.0.0.1:{silent.getsockname()[1]}",
            timeout=1,
        )
        with pytest.raises(MailDownError):
            client.send("ana@empresa.mx", "a", "b")


def test_the_key_is_not_shown() -> None:
    assert KEY not in repr(Account(KEY, SENDER, "Docta"))


class TestCommand:
    def test_without_an_address_sends_nothing(self, brevo: FakeBrevo) -> None:
        out = StringIO()
        call_command("probar_correo", stdout=out)
        assert "Brevo acepta la clave" in out.getvalue()
        assert (brevo.checked, brevo.sent) == (1, [])

    def test_with_an_address_sends_one(self, brevo: FakeBrevo) -> None:
        call_command("probar_correo", "ana@empresa.mx", stdout=StringIO())
        assert [message["to"][0]["email"] for message in brevo.sent] == ["ana@empresa.mx"]

    def test_explains_a_wrong_key(self, brevo: FakeBrevo, settings: Settings) -> None:
        settings.BREVO_API_KEY = SecretStr("xkeysib-otra")
        with pytest.raises(CommandError, match="BREVO_API_KEY") as caught:
            call_command("probar_correo")
        assert "xkeysib-otra" not in str(caught.value)

    def test_explains_what_is_missing(self) -> None:
        with pytest.raises(CommandError, match="Faltan"):
            call_command("probar_correo")

    def test_says_when_brevo_is_down(self, brevo: FakeBrevo) -> None:
        brevo.fail(503)
        with pytest.raises(CommandError, match="Inténtalo en unos minutos"):
            call_command("probar_correo")


class TestSettings:
    def env(self, **values: str) -> Env:
        base = {"django_secret_key": "x", "database_url": "x", "email_host": ""}
        return Env(_env_file=None, **{**base, **values})  # type: ignore[call-arg, arg-type]

    def test_the_key_needs_a_sender(self) -> None:
        with pytest.raises(ValidationError, match="BREVO_FROM_EMAIL"):
            self.env(brevo_api_key=KEY, brevo_from_email="")

    def test_the_smtp_key_is_not_the_one(self) -> None:
        with pytest.raises(ValidationError, match="clave de SMTP") as caught:
            self.env(brevo_api_key="xsmtpsib-secreta", brevo_from_email=SENDER)
        assert "secreta" not in str(caught.value)

    def test_a_local_mailbox_does_not_need_it(self) -> None:
        assert self.env(brevo_api_key=KEY, email_host="mailpit").email_host == "mailpit"
