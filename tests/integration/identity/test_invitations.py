import re
from datetime import timedelta

import pytest
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client
from django.utils import timezone

from motor_rag.identity.models import Invitation, User

pytestmark = pytest.mark.django_db
PASSWORD = "Clave-nueva-segura-2026"


def invite(email: str = "luis@empresa.mx", role: str = "member") -> str:
    call_command("invitar", email, "Luis Pérez", "--rol", role)
    match = re.search(r"http://localhost:8000(/invitacion/\S+/)", str(mail.outbox[-1].body))
    assert match
    return match.group(1)


def test_invitation_creates_the_account_and_logs_in(client: Client) -> None:
    path = invite(role="auditor")
    assert client.get(path).status_code == 200
    response = client.post(path, {"password1": PASSWORD, "password2": PASSWORD})
    assert response["Location"] == "/cuenta/seguridad/"
    user = User.objects.get(email="luis@empresa.mx")
    assert user.full_name == "Luis Pérez"
    assert user.platform_role == "auditor"
    assert client.get("/cuenta/seguridad/").status_code == 200


def test_invitation_link_works_once(client: Client) -> None:
    path = invite()
    client.post(path, {"password1": PASSWORD, "password2": PASSWORD})
    assert Client().get(path).status_code == 404


def test_expired_invitation_is_rejected(client: Client) -> None:
    path = invite()
    Invitation.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
    assert client.get(path).status_code == 404


def test_new_invitation_replaces_the_pending_one(client: Client) -> None:
    first = invite()
    second = invite()
    assert client.get(first).status_code == 404
    assert client.get(second).status_code == 200
    assert Invitation.objects.filter(revoked_at__isnull=True).count() == 1


def test_existing_account_cannot_be_invited() -> None:
    User.objects.create_user("luis@empresa.mx", "Luis", PASSWORD)
    with pytest.raises(CommandError, match="Ya existe una cuenta"):
        invite()


def test_only_the_hash_of_the_link_is_stored() -> None:
    path = invite()
    token = path.split("/")[2]
    assert not Invitation.objects.filter(token_hash=token).exists()
