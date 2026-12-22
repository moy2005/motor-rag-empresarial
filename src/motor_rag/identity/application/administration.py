"""Gestión de personas por el administrador de la plataforma. Todo queda en la bitácora."""

from datetime import datetime
from uuid import UUID

from motor_rag.audit.api import record_event
from motor_rag.identity.application.invitations import invite
from motor_rag.identity.application.ports import (
    Accounts,
    Invitations,
    Mailer,
    Sessions,
    UrlBuilder,
)
from motor_rag.identity.domain.accounts import (
    Account,
    Actions,
    InvitationSummary,
    PeoplePage,
    PersonSummary,
)
from motor_rag.identity.domain.errors import OwnAccountError
from motor_rag.identity.domain.roles import PlatformRole
from motor_rag.shared.domain.errors import NotFoundError

PERSON = "user"
PEOPLE_PER_PAGE = 50


def require_admin(actor_id: UUID, accounts: Accounts) -> Account:
    """Quien no administra recibe lo mismo que si la página no existiera."""
    actor = accounts.get_active(actor_id)
    if actor is None or actor.platform_role is not PlatformRole.ADMIN:
        raise NotFoundError
    return actor


def _other_person(actor_id: UUID, user_id: UUID, accounts: Accounts) -> PersonSummary:
    require_admin(actor_id, accounts)
    if actor_id == user_id:
        raise OwnAccountError
    person = accounts.find_person(user_id)
    if person is None:
        raise NotFoundError
    return person


def list_people(actor_id: UUID, text: str, number: int, *, accounts: Accounts) -> PeoplePage:
    """`text` busca en el nombre y el correo. Una página que no existe da la última."""
    require_admin(actor_id, accounts)
    total = accounts.count_people(text)
    number = min(max(number, 1), max(1, -(-total // PEOPLE_PER_PAGE)))
    people = accounts.list_people(text, (number - 1) * PEOPLE_PER_PAGE, PEOPLE_PER_PAGE)
    return PeoplePage(tuple(people), total, number, PEOPLE_PER_PAGE)


def list_invitations(
    actor_id: UUID, *, now: datetime, accounts: Accounts, invitations: Invitations
) -> list[InvitationSummary]:
    require_admin(actor_id, accounts)
    return invitations.list_pending(now)


def invite_person(
    actor_id: UUID,
    email: str,
    full_name: str,
    platform_role: PlatformRole,
    *,
    ip: str,
    now: datetime,
    accounts: Accounts,
    invitations: Invitations,
    mailer: Mailer,
    url_for: UrlBuilder,
) -> UUID:
    require_admin(actor_id, accounts)
    return invite(
        email,
        full_name,
        platform_role,
        invited_by=actor_id,
        ip=ip,
        now=now,
        accounts=accounts,
        invitations=invitations,
        mailer=mailer,
        url_for=url_for,
    )


def revoke_invitation(
    actor_id: UUID,
    invitation_id: UUID,
    *,
    ip: str,
    now: datetime,
    accounts: Accounts,
    invitations: Invitations,
) -> None:
    require_admin(actor_id, accounts)
    if not invitations.revoke(invitation_id, now):
        raise NotFoundError
    record_event(
        Actions.INVITATION_REVOKED,
        actor_id=actor_id,
        object_type="invitation",
        object_id=str(invitation_id),
        ip=ip or None,
    )


def deactivate(
    actor_id: UUID, user_id: UUID, *, ip: str, accounts: Accounts, sessions: Sessions
) -> None:
    """Corta el acceso de inmediato: cierra sus sesiones y su alcance queda vacío."""
    person = _other_person(actor_id, user_id, accounts)
    if not person.is_active:
        return
    accounts.set_active(user_id, active=False)
    closed = sessions.revoke_all_except(user_id, keep_key=None)
    record_event(
        Actions.ACCOUNT_DEACTIVATED,
        actor_id=actor_id,
        object_type=PERSON,
        object_id=str(user_id),
        metadata={"closed_sessions": closed},
        ip=ip or None,
    )


def reactivate(actor_id: UUID, user_id: UUID, *, ip: str, accounts: Accounts) -> None:
    person = _other_person(actor_id, user_id, accounts)
    if person.is_active:
        return
    accounts.set_active(user_id, active=True)
    record_event(
        Actions.ACCOUNT_REACTIVATED,
        actor_id=actor_id,
        object_type=PERSON,
        object_id=str(user_id),
        ip=ip or None,
    )


def change_platform_role(
    actor_id: UUID, user_id: UUID, role: PlatformRole, *, ip: str, accounts: Accounts
) -> None:
    """Como nadie cambia su propio rol, siempre queda al menos un administrador."""
    person = _other_person(actor_id, user_id, accounts)
    if person.platform_role is role:
        return
    accounts.set_platform_role(user_id, role)
    record_event(
        Actions.PLATFORM_ROLE_CHANGED,
        actor_id=actor_id,
        object_type=PERSON,
        object_id=str(user_id),
        metadata={"role": role.value, "previous_role": person.platform_role.value},
        ip=ip or None,
    )
