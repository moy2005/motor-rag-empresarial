import re

import pytest
from django.core import mail
from django.test import Client

from motor_rag.audit.models import AuditEvent
from motor_rag.identity.models import Invitation, User, UserSession
from tests.integration.identity.conftest import PASSWORD, log_in

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_client(client: Client) -> Client:
    User.objects.create_user("jefa@empresa.mx", "Jefa", PASSWORD, platform_role="admin")
    log_in(client, "jefa@empresa.mx")
    return client


def last_action() -> str:
    event = AuditEvent.objects.order_by("-id").first()
    assert event
    return event.action


@pytest.mark.parametrize("role", ["member", "auditor"])
def test_people_page_is_only_for_admins(client: Client, person: User, role: str) -> None:
    person.platform_role = role
    person.save()
    log_in(client)
    assert client.get("/gestion/personas/").status_code == 404
    assert client.post(f"/gestion/personas/{person.id}/desactivar/").status_code == 404


def test_admin_sees_everyone(admin_client: Client, person: User) -> None:
    page = admin_client.get("/gestion/personas/").content.decode()
    assert "ana@empresa.mx" in page
    assert "jefa@empresa.mx" in page


def test_admin_invites_with_a_platform_role(admin_client: Client) -> None:
    data = {"email": "luis@empresa.mx", "full_name": "Luis Pérez", "platform_role": "auditor"}
    response = admin_client.post("/gestion/personas/", data)
    assert response.status_code == 302
    assert mail.outbox[-1].to == ["luis@empresa.mx"]
    invitation = Invitation.objects.get()
    assert invitation.platform_role == "auditor"
    assert invitation.invited_by is not None
    assert "luis@empresa.mx" in admin_client.get("/gestion/personas/").content.decode()


def test_inviting_an_existing_account_shows_the_error(admin_client: Client, person: User) -> None:
    data = {"email": "ana@empresa.mx", "full_name": "Ana", "platform_role": "member"}
    response = admin_client.post("/gestion/personas/", data)
    assert response.status_code == 422
    assert "Ya existe una cuenta con ese correo." in response.content.decode()


def test_cancelled_invitation_link_stops_working(admin_client: Client) -> None:
    admin_client.post(
        "/gestion/personas/",
        {"email": "luis@empresa.mx", "full_name": "Luis", "platform_role": "member"},
    )
    match = re.search(r"(/invitacion/\S+/)", str(mail.outbox[-1].body))
    assert match
    invitation = Invitation.objects.get()
    admin_client.post(f"/gestion/invitaciones/{invitation.id}/cancelar/")
    assert Client().get(match.group(1)).status_code == 404
    assert last_action() == "identity.invitation_revoked"
    again = admin_client.post(f"/gestion/invitaciones/{invitation.id}/cancelar/")
    assert again.status_code == 404


def test_deactivation_closes_sessions_and_blocks_login(admin_client: Client, person: User) -> None:
    ana = Client()
    log_in(ana)
    admin_client.post(f"/gestion/personas/{person.id}/desactivar/")
    assert not UserSession.objects.filter(user=person).exists()
    assert ana.get("/cuenta/seguridad/").status_code == 302
    assert (
        Client().post("/entrar/", {"email": "ana@empresa.mx", "password": PASSWORD}).status_code
        == 422
    )
    event = AuditEvent.objects.get(action="identity.account_deactivated")
    assert event.object_id == str(person.id)
    assert event.metadata == {"closed_sessions": 1}


def test_reactivation(admin_client: Client, person: User) -> None:
    person.is_active = False
    person.save()
    admin_client.post(f"/gestion/personas/{person.id}/reactivar/")
    person.refresh_from_db()
    assert person.is_active
    assert last_action() == "identity.account_reactivated"


def test_change_platform_role(admin_client: Client, person: User) -> None:
    admin_client.post(f"/gestion/personas/{person.id}/rol/", {"platform_role": "auditor"})
    person.refresh_from_db()
    assert person.platform_role == "auditor"
    event = AuditEvent.objects.order_by("-id").first()
    assert event
    assert event.metadata == {"role": "auditor", "previous_role": "member"}


def test_invalid_role_changes_nothing(admin_client: Client, person: User) -> None:
    admin_client.post(f"/gestion/personas/{person.id}/rol/", {"platform_role": "dios"})
    person.refresh_from_db()
    assert person.platform_role == "member"


def test_admin_cannot_lock_themself_out(admin_client: Client) -> None:
    me = User.objects.get(email="jefa@empresa.mx")
    response = admin_client.post(f"/gestion/personas/{me.id}/desactivar/", follow=True)
    assert "No puedes desactivar tu propia cuenta" in response.content.decode()
    admin_client.post(f"/gestion/personas/{me.id}/rol/", {"platform_role": "member"})
    me.refresh_from_db()
    assert me.is_active
    assert me.platform_role == "admin"


def test_unknown_person_is_404(admin_client: Client) -> None:
    from uuid import uuid4

    assert admin_client.post(f"/gestion/personas/{uuid4()}/desactivar/").status_code == 404


def test_actions_require_post(admin_client: Client, person: User) -> None:
    assert admin_client.get(f"/gestion/personas/{person.id}/desactivar/").status_code == 405
