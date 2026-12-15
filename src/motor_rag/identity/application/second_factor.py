"""Activar y desactivar la verificación en dos pasos (opcional para todos)."""

from datetime import datetime

from motor_rag.audit.api import record_event
from motor_rag.identity.application.ports import Accounts, SecondFactors
from motor_rag.identity.domain import totp
from motor_rag.identity.domain.accounts import Account, Actions
from motor_rag.identity.domain.errors import InvalidCredentialsError, InvalidSecondFactorError
from motor_rag.identity.domain.tokens import hash_secret, new_backup_codes
from motor_rag.shared.domain.errors import ConflictError


class SecondFactorAlreadyEnabledError(ConflictError):
    code = "second_factor_enabled"
    title = "La verificación en dos pasos ya está activa."


def start_enrollment(account: Account, *, issuer: str, factors: SecondFactors) -> tuple[str, str]:
    """Devuelve la clave y la dirección `otpauth://` para el código QR."""
    if account.has_second_factor:
        raise SecondFactorAlreadyEnabledError
    secret = factors.pending_secret(account.id)
    if secret is None:
        secret = totp.new_secret()
        factors.start(account.id, secret)
    return secret, totp.provisioning_uri(secret, account=account.email, issuer=issuer)


def confirm_enrollment(
    account: Account, code: str, *, ip: str, now: datetime, factors: SecondFactors
) -> list[str]:
    """Activa la app si el código es correcto y devuelve los códigos de respaldo, una sola vez."""
    if account.has_second_factor:
        raise SecondFactorAlreadyEnabledError
    secret = factors.pending_secret(account.id)
    step = totp.matching_step(secret, code, now.timestamp(), after_step=None) if secret else None
    if step is None:
        raise InvalidSecondFactorError
    codes = new_backup_codes()
    factors.confirm(account.id, step, [hash_secret(c) for c in codes], now)
    record_event(
        Actions.TWO_FACTOR_ENABLED,
        actor_id=account.id,
        object_type="user",
        object_id=str(account.id),
        ip=ip or None,
    )
    return codes


def disable(
    account: Account, password: str, *, ip: str, accounts: Accounts, factors: SecondFactors
) -> None:
    _require_password(account, password, accounts=accounts)
    factors.remove(account.id)
    record_event(
        Actions.TWO_FACTOR_DISABLED,
        actor_id=account.id,
        object_type="user",
        object_id=str(account.id),
        ip=ip or None,
    )


def regenerate_backup_codes(
    account: Account, password: str, *, ip: str, accounts: Accounts, factors: SecondFactors
) -> list[str]:
    if not account.has_second_factor:
        raise InvalidSecondFactorError
    _require_password(account, password, accounts=accounts)
    codes = new_backup_codes()
    factors.replace_backup_codes(account.id, [hash_secret(c) for c in codes])
    record_event(
        Actions.BACKUP_CODES_REGENERATED,
        actor_id=account.id,
        object_type="user",
        object_id=str(account.id),
        ip=ip or None,
    )
    return codes


def _require_password(account: Account, password: str, *, accounts: Accounts) -> None:
    """Las acciones que bajan la seguridad piden la contraseña otra vez."""
    if accounts.check_password(account.email, password) is None:
        raise InvalidCredentialsError("La contraseña no es correcta.")
