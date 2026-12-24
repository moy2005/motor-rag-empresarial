"""Recuperación de contraseña por correo. La respuesta es igual exista o no la cuenta, también en
lo que tarda."""

from datetime import datetime
from uuid import UUID

from motor_rag.audit.api import count_events, record_event
from motor_rag.identity.application.authentication import confirm_password
from motor_rag.identity.application.ports import (
    Accounts,
    Mailer,
    PasswordResetLinks,
    Sessions,
    UrlBuilder,
)
from motor_rag.identity.domain import throttling
from motor_rag.identity.domain.accounts import Actions
from motor_rag.identity.domain.errors import InvalidLinkError
from motor_rag.identity.domain.tokens import email_key

MAX_RESET_EMAILS_PER_WINDOW = 3


def request_password_reset(
    email: str,
    *,
    ip: str,
    now: datetime,
    accounts: Accounts,
    links: PasswordResetLinks,
    mailer: Mailer,
    url_for: UrlBuilder,
) -> None:
    key = email_key(email)
    recent = count_events(
        Actions.PASSWORD_RESET_REQUESTED,
        since=now - throttling.WINDOW,
        object_type="login",
        object_id=key,
    )
    record_event(
        Actions.PASSWORD_RESET_REQUESTED, object_type="login", object_id=key, ip=ip or None
    )
    if recent >= MAX_RESET_EMAILS_PER_WINDOW:
        return
    account = accounts.find_active_by_email(email)
    # Sin cuenta se hace y se encola lo mismo: responder más rápido lo delataría.
    mailer.send(
        account.email if account else None,
        "password_reset",
        {
            "full_name": account.full_name if account else "",
            "url": url_for(links.path_for(account.id) if account else links.decoy_path()),
        },
    )


def check_reset_link(uidb64: str, token: str, *, links: PasswordResetLinks) -> UUID:
    user_id = links.user_for(uidb64, token)
    if user_id is None:
        raise InvalidLinkError
    return user_id


def reset_password(
    uidb64: str,
    token: str,
    new_password: str,
    *,
    ip: str,
    accounts: Accounts,
    links: PasswordResetLinks,
    sessions: Sessions,
) -> UUID:
    user_id = check_reset_link(uidb64, token, links=links)
    accounts.set_password(user_id, new_password)
    # Quien tenía la contraseña anterior no conserva ninguna sesión abierta.
    sessions.revoke_all_except(user_id, keep_key=None)
    record_event(
        Actions.PASSWORD_RESET_COMPLETED,
        actor_id=user_id,
        object_type="user",
        object_id=str(user_id),
        ip=ip or None,
    )
    return user_id


def change_password(
    user_id: UUID,
    email: str,
    current: str,
    new_password: str,
    *,
    ip: str,
    now: datetime,
    current_key: str | None,
    accounts: Accounts,
    sessions: Sessions,
) -> None:
    confirm_password(user_id, email, current, ip=ip, now=now, accounts=accounts)
    accounts.set_password(user_id, new_password)
    # Las demás sesiones se cierran; la actual sigue abierta.
    sessions.revoke_all_except(user_id, keep_key=current_key)
    record_event(
        Actions.PASSWORD_CHANGED,
        actor_id=user_id,
        object_type="user",
        object_id=str(user_id),
        ip=ip or None,
    )
