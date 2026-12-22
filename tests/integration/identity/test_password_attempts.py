"""Límites de intentos que no se saltan (auditoría de la fase 9)."""

import threading

import pytest
from django.db import connection
from django.test import Client
from django.utils import timezone

from motor_rag.audit.models import AuditEvent
from motor_rag.identity.application.authentication import sign_in
from motor_rag.identity.domain.errors import InvalidCredentialsError, TooManyAttemptsError
from motor_rag.identity.infrastructure.gateways import DjangoAccounts
from motor_rag.identity.models import User
from tests.integration.identity.conftest import PASSWORD, log_in


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("path", "data"),
    [
        (
            "/cuenta/contrasena/",
            {"current": "mala", "password1": "Otra-larga-2026!", "password2": "Otra-larga-2026!"},
        ),
        ("/cuenta/verificacion/desactivar/", {"password": "mala"}),
    ],
)
def test_an_open_session_cannot_guess_the_password(
    client: Client, person: User, path: str, data: dict[str, str]
) -> None:
    log_in(client)
    for _ in range(5):
        client.post(path, data)
    failed = AuditEvent.objects.filter(action="identity.password_check_failed")
    assert failed.count() == 5
    right = {key: PASSWORD if value == "mala" else value for key, value in data.items()}
    page = client.post(path, right, follow=True).content.decode()
    assert "Demasiados intentos" in page
    assert failed.count() == 5
    person.refresh_from_db()
    assert person.check_password(PASSWORD)


@pytest.mark.django_db(transaction=True)
def test_many_attempts_at_once_do_not_pass_the_limit() -> None:
    User.objects.create_user("ana@empresa.mx", "Ana", PASSWORD)
    results: list[str] = []
    start = threading.Barrier(15)

    def attempt() -> None:
        start.wait()
        try:
            sign_in("ana@empresa.mx", "mala", ip="", now=timezone.now(), accounts=DjangoAccounts())
        except (InvalidCredentialsError, TooManyAttemptsError) as error:
            results.append(error.code)
        finally:
            connection.close()

    threads = [threading.Thread(target=attempt) for _ in range(15)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results.count("invalid_credentials") == 5
    assert results.count("too_many_attempts") == 10
