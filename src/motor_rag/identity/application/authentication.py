"""Inicio de sesión con límite de intentos y segundo factor opcional."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from motor_rag.audit.api import count_events, record_event, take_turns
from motor_rag.identity.application.ports import Accounts, SecondFactors
from motor_rag.identity.domain import throttling, totp
from motor_rag.identity.domain.accounts import Account, Actions
from motor_rag.identity.domain.errors import (
    InvalidCredentialsError,
    InvalidSecondFactorError,
    TooManyAttemptsError,
)
from motor_rag.identity.domain.tokens import email_key, hash_secret, normalize_backup_code
from motor_rag.shared.domain.errors import DomainError


@dataclass(frozen=True, slots=True)
class SignInResult:
    account: Account
    needs_second_factor: bool


def sign_in(
    email: str, password: str, *, ip: str, now: datetime, accounts: Accounts
) -> SignInResult:
    key = email_key(email)
    # Por turnos: muchas peticiones a la vez no pasan del límite. El error se lanza afuera para
    # que el intento fallido quede registrado.
    with take_turns(f"login:{key}"):
        result = _try_password(key, email, password, ip=ip, now=now, accounts=accounts)
    if isinstance(result, DomainError):
        raise result
    return result


def _try_password(
    key: str, email: str, password: str, *, ip: str, now: datetime, accounts: Accounts
) -> SignInResult | DomainError:
    since = now - throttling.WINDOW
    account_failures = count_events(
        Actions.LOGIN_FAILED, since=since, object_type="login", object_id=key
    )
    ip_failures = count_events(Actions.LOGIN_FAILED, since=since, ip=ip) if ip else 0
    if throttling.is_throttled(account_failures=account_failures, ip_failures=ip_failures):
        record_event(Actions.LOGIN_BLOCKED, object_type="login", object_id=key, ip=ip or None)
        return TooManyAttemptsError()

    account = accounts.check_password(email, password)
    if account is None:
        record_event(Actions.LOGIN_FAILED, object_type="login", object_id=key, ip=ip or None)
        return InvalidCredentialsError()

    if account.has_second_factor:
        record_event(Actions.PASSWORD_VERIFIED, actor_id=account.id, ip=ip or None)
        return SignInResult(account, needs_second_factor=True)

    _complete(account, ip=ip, now=now, accounts=accounts, method="password")
    return SignInResult(account, needs_second_factor=False)


def verify_second_factor(
    user_id: UUID,
    code: str,
    *,
    ip: str,
    now: datetime,
    accounts: Accounts,
    factors: SecondFactors,
) -> Account:
    with take_turns(f"second-factor:{user_id}"):
        result = _try_code(user_id, code, ip=ip, now=now, accounts=accounts, factors=factors)
    if isinstance(result, DomainError):
        raise result
    return result


def _try_code(
    user_id: UUID,
    code: str,
    *,
    ip: str,
    now: datetime,
    accounts: Accounts,
    factors: SecondFactors,
) -> Account | DomainError:
    account = accounts.get_active(user_id)
    if account is None or not account.has_second_factor:
        return InvalidSecondFactorError()
    since = now - throttling.WINDOW
    failures = count_events(
        Actions.SECOND_FACTOR_FAILED, since=since, object_type="user", object_id=str(user_id)
    )
    if failures >= throttling.MAX_SECOND_FACTOR_FAILURES:
        return TooManyAttemptsError()

    method = _check_code(user_id, code, now=now, factors=factors)
    if method is None:
        record_event(
            Actions.SECOND_FACTOR_FAILED,
            actor_id=user_id,
            object_type="user",
            object_id=str(user_id),
            ip=ip or None,
        )
        return InvalidSecondFactorError()

    _complete(account, ip=ip, now=now, accounts=accounts, method=method)
    return account


def confirm_password(
    account_id: UUID, email: str, password: str, *, ip: str, now: datetime, accounts: Accounts
) -> None:
    """Pide otra vez la contraseña a quien ya entró. También tiene límite: con una sesión ajena
    abierta, aquí se podrían probar contraseñas sin fin."""
    person = str(account_id)
    with take_turns(f"password:{account_id}"):
        failures = count_events(
            Actions.PASSWORD_CHECK_FAILED,
            since=now - throttling.WINDOW,
            object_type="user",
            object_id=person,
        )
        blocked = failures >= throttling.MAX_FAILURES_PER_ACCOUNT
        correct = not blocked and accounts.check_password(email, password) is not None
        if not blocked and not correct:
            record_event(
                Actions.PASSWORD_CHECK_FAILED,
                actor_id=account_id,
                ip=ip or None,
                object_type="user",
                object_id=person,
            )
    if blocked:
        raise TooManyAttemptsError
    if not correct:
        raise InvalidCredentialsError("La contraseña actual no es correcta.")


def record_logout(user_id: UUID, *, ip: str) -> None:
    record_event(Actions.LOGOUT, actor_id=user_id, ip=ip or None)


def _check_code(user_id: UUID, code: str, *, now: datetime, factors: SecondFactors) -> str | None:
    device = factors.secret_and_last_step(user_id)
    if device is not None:
        secret, last_step = device
        step = totp.matching_step(secret, code, now.timestamp(), after_step=last_step)
        if step is not None and factors.accept_step(user_id, step):
            return "totp"
    backup = normalize_backup_code(code)
    if backup and factors.use_backup_code(user_id, hash_secret(backup), now):
        return "backup_code"
    return None


def _complete(account: Account, *, ip: str, now: datetime, accounts: Accounts, method: str) -> None:
    accounts.touch_last_login(account.id, now)
    record_event(
        Actions.LOGIN_SUCCEEDED,
        actor_id=account.id,
        object_type="user",
        object_id=str(account.id),
        metadata={"method": method},
        ip=ip or None,
    )
