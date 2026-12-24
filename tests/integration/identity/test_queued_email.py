"""El correo sale desde una tarea, con reintentos y sin dejar rastro (ADR 0041)."""

import logging
from collections.abc import Callable

import pytest
from django.core import mail
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from pytest_django.fixtures import Settings

from motor_rag.audit.models import AuditEvent
from motor_rag.identity.infrastructure.gateways import SEND_EMAIL_TASK, DjangoMailer, QueuedMailer
from motor_rag.identity.infrastructure.secret_box import SealedSecretError, unseal
from motor_rag.identity.interface.tasks import send_email
from motor_rag.identity.models import Invitation, User
from motor_rag.shared.infrastructure import queue
from motor_rag.shared.infrastructure.brevo import MailRejectedError
from tests.fixtures.brevo import FakeBrevo
from tests.integration.identity.conftest import PASSWORD, log_in

LETTER = ("ana@empresa.mx", "invitation", {"full_name": "Ana Ruiz", "url": "https://x/secreto/"})
type Queued = list[tuple[str, ...]]


@pytest.fixture
def queued(monkeypatch: pytest.MonkeyPatch) -> Queued:
    """La cola sin nadie que la atienda: guarda lo que se le manda."""
    messages: Queued = []

    def keep(*message: str) -> bool:
        messages.append(message)
        return True

    monkeypatch.setattr(queue, "send", keep)
    return messages


def test_the_queue_cannot_read_it(queued: Queued) -> None:
    QueuedMailer().send(*LETTER)
    [(task, sealed)] = queued
    assert task == SEND_EMAIL_TASK
    assert not any(part in sealed for part in ("ana", "secreto", "invitation"))
    with pytest.raises(SealedSecretError):
        unseal(sealed)  # la llave del 2FA no lo abre


@pytest.mark.django_db
def test_an_unknown_account_queues_the_same(client: Client, person: User, queued: Queued) -> None:
    """Hallazgo B3: responder más rápido delataba que la cuenta no existe."""
    queries = []
    for email in ("ana@empresa.mx", "nadie@empresa.mx"):
        with CaptureQueriesContext(
            connection,
        ) as captured:
            client.post("/recuperar/", {"email": email})
        queries.append(len(captured))
    assert queries[0] == queries[1]
    assert [task for task, _ in queued] == [SEND_EMAIL_TASK] * 2
    assert mail.outbox == []
    for _, sealed in queued:
        send_email(sealed)
    assert [message.to for message in mail.outbox] == [["ana@empresa.mx"]]


def test_retries_until_brevo_answers(brevo: FakeBrevo) -> None:
    brevo.fail(503, times=2)
    QueuedMailer().send(*LETTER)
    assert len(brevo.sent) == 1
    assert "https://x/secreto/" in brevo.sent[0]["textContent"]


def test_does_not_retry_a_rejection(brevo: FakeBrevo) -> None:
    brevo.fail(400, "invalid_parameter")
    QueuedMailer().send(*LETTER)
    assert (brevo.answers, brevo.sent) == ([], [])


@pytest.mark.parametrize("status", [400, 503])
def test_a_failure_leaves_no_trace(
    brevo: FakeBrevo, caplog: pytest.LogCaptureFixture, status: int
) -> None:
    brevo.fail(status, "invalid_parameter", times=10)
    with caplog.at_level(logging.DEBUG):
        QueuedMailer().send(*LETTER)
    assert SEND_EMAIL_TASK in caplog.text
    assert "ana@" not in caplog.text
    assert "secreto" not in caplog.text


@pytest.mark.django_db
class TestQueueDown:
    @pytest.fixture(autouse=True)
    def down(self, settings: Settings, real_queue: Callable[..., bool]) -> None:
        settings.CELERY_BROKER_URL = "redis://127.0.0.1:1/0"  # nadie escucha en ese puerto

    @pytest.mark.parametrize("email", ["ana@empresa.mx", "nadie@empresa.mx"])
    def test_recovery_says_so_with_or_without_account(
        self, client: Client, person: User, email: str
    ) -> None:
        response = client.post("/recuperar/", {"email": email})
        assert response.status_code == 503
        assert "El correo no pudo salir" in response.content.decode()

    def test_an_invitation_is_not_saved(self, client: Client) -> None:
        User.objects.create_user("jefa@empresa.mx", "Jefa", PASSWORD, platform_role="admin")
        log_in(client, "jefa@empresa.mx")
        data = {"email": "luis@empresa.mx", "full_name": "Luis", "platform_role": "member"}
        response = client.post("/gestion/personas/", data)
        assert response.status_code == 422
        assert "No se guardó nada" in response.content.decode()
        assert not Invitation.objects.exists()
        assert not AuditEvent.objects.filter(action="identity.invitation_sent").exists()


def test_from_the_terminal_a_failure_is_seen(brevo: FakeBrevo) -> None:
    brevo.fail(401, "unauthorized")
    with pytest.raises(MailRejectedError):
        DjangoMailer().send(*LETTER)
