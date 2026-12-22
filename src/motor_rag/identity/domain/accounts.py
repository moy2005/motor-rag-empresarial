from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from motor_rag.identity.domain.roles import PlatformRole


@dataclass(frozen=True, slots=True)
class Account:
    id: UUID
    email: str
    full_name: str
    platform_role: PlatformRole
    has_second_factor: bool


@dataclass(frozen=True, slots=True)
class PersonSummary:
    """Una fila de la lista de personas que ve el administrador."""

    id: UUID
    email: str
    full_name: str
    platform_role: PlatformRole
    is_active: bool
    has_second_factor: bool
    joined_at: datetime
    last_login: datetime | None


@dataclass(frozen=True, slots=True)
class PeoplePage:
    """Un tramo de la lista de personas; `number` empieza en 1."""

    people: tuple[PersonSummary, ...]
    total: int
    number: int
    size: int

    @property
    def first(self) -> int:
        return (self.number - 1) * self.size + 1 if self.people else 0

    @property
    def last(self) -> int:
        return (self.number - 1) * self.size + len(self.people)

    @property
    def previous(self) -> int | None:
        return self.number - 1 if self.number > 1 else None

    @property
    def next(self) -> int | None:
        return self.number + 1 if self.last < self.total else None


@dataclass(frozen=True, slots=True)
class InvitationSummary:
    id: UUID
    email: str
    full_name: str
    platform_role: PlatformRole
    created_at: datetime
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class SessionInfo:
    public_id: UUID
    started_at: datetime
    ip: str | None
    device: str
    is_current: bool


class Actions:
    """Acciones de la bitácora que registra este módulo."""

    LOGIN_SUCCEEDED = "identity.login_succeeded"
    LOGIN_FAILED = "identity.login_failed"
    LOGIN_BLOCKED = "identity.login_blocked"
    PASSWORD_VERIFIED = "identity.password_verified"  # noqa: S105
    SECOND_FACTOR_FAILED = "identity.second_factor_failed"
    LOGOUT = "identity.logout"
    PASSWORD_RESET_REQUESTED = "identity.password_reset_requested"  # noqa: S105
    PASSWORD_RESET_COMPLETED = "identity.password_reset_completed"  # noqa: S105
    PASSWORD_CHECK_FAILED = "identity.password_check_failed"  # noqa: S105
    PASSWORD_CHANGED = "identity.password_changed"  # noqa: S105
    INVITATION_SENT = "identity.invitation_sent"
    INVITATION_ACCEPTED = "identity.invitation_accepted"
    INVITATION_REVOKED = "identity.invitation_revoked"
    SESSION_REVOKED = "identity.session_revoked"
    OTHER_SESSIONS_REVOKED = "identity.other_sessions_revoked"
    TWO_FACTOR_ENABLED = "identity.two_factor_enabled"
    TWO_FACTOR_DISABLED = "identity.two_factor_disabled"
    ACCOUNT_DEACTIVATED = "identity.account_deactivated"
    ACCOUNT_REACTIVATED = "identity.account_reactivated"
    PLATFORM_ROLE_CHANGED = "identity.platform_role_changed"
    BACKUP_CODES_REGENERATED = "identity.backup_codes_regenerated"
