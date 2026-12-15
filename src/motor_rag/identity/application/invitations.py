"""Alta por invitación: nadie crea su propia cuenta."""

from datetime import datetime, timedelta
from uuid import UUID

from motor_rag.audit.api import record_event
from motor_rag.identity.application.ports import (
    Accounts,
    Invitations,
    Mailer,
    PendingInvitation,
    UrlBuilder,
)
from motor_rag.identity.domain.accounts import Account, Actions
from motor_rag.identity.domain.errors import AccountExistsError, InvalidLinkError
from motor_rag.identity.domain.roles import PlatformRole
from motor_rag.identity.domain.tokens import hash_secret, new_link_token

INVITATION_LIFETIME = timedelta(days=7)
INVITATION_PATH = "/invitacion/{token}/"


def invite(
    email: str,
    full_name: str,
    platform_role: PlatformRole,
    *,
    invited_by: UUID | None,
    ip: str,
    now: datetime,
    accounts: Accounts,
    invitations: Invitations,
    mailer: Mailer,
    url_for: UrlBuilder,
) -> UUID:
    email = email.strip().lower()
    if accounts.exists(email):
        raise AccountExistsError
    token = new_link_token()
    invitation_id = invitations.replace_pending(
        email,
        full_name.strip(),
        platform_role,
        hash_secret(token),
        invited_by,
        now + INVITATION_LIFETIME,
    )
    record_event(
        Actions.INVITATION_SENT,
        actor_id=invited_by,
        object_type="invitation",
        object_id=str(invitation_id),
        metadata={"platform_role": platform_role.value},
        ip=ip or None,
    )
    mailer.send(
        email,
        "invitation",
        {"full_name": full_name.strip(), "url": url_for(INVITATION_PATH.format(token=token))},
    )
    return invitation_id


def find_invitation(token: str, *, now: datetime, invitations: Invitations) -> PendingInvitation:
    invitation = invitations.find_pending(hash_secret(token), now)
    if invitation is None:
        raise InvalidLinkError
    return invitation


def accept_invitation(
    token: str,
    password: str,
    *,
    ip: str,
    now: datetime,
    accounts: Accounts,
    invitations: Invitations,
) -> Account:
    invitation = find_invitation(token, now=now, invitations=invitations)
    if accounts.exists(invitation.email):
        raise AccountExistsError
    account = accounts.create(
        invitation.email, invitation.full_name, password, PlatformRole(invitation.platform_role)
    )
    invitations.mark_accepted(invitation.id, now)
    record_event(
        Actions.INVITATION_ACCEPTED,
        actor_id=account.id,
        object_type="invitation",
        object_id=str(invitation.id),
        ip=ip or None,
    )
    return account
