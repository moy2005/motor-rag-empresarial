"""Sesiones activas: verlas y cerrarlas a distancia."""

from datetime import datetime
from uuid import UUID

from motor_rag.audit.api import record_event
from motor_rag.identity.application.ports import Sessions
from motor_rag.identity.domain.accounts import Actions, SessionInfo
from motor_rag.shared.domain.errors import NotFoundError


def list_sessions(
    user_id: UUID, *, current_key: str | None, now: datetime, sessions: Sessions
) -> list[SessionInfo]:
    return sessions.list_active(user_id, current_key, now)


def revoke_session(user_id: UUID, public_id: UUID, *, ip: str, sessions: Sessions) -> None:
    if not sessions.revoke(user_id, public_id):
        raise NotFoundError
    record_event(
        Actions.SESSION_REVOKED,
        actor_id=user_id,
        object_type="session",
        object_id=str(public_id),
        ip=ip or None,
    )


def revoke_other_sessions(
    user_id: UUID, *, current_key: str | None, ip: str, sessions: Sessions
) -> int:
    closed = sessions.revoke_all_except(user_id, keep_key=current_key)
    record_event(
        Actions.OTHER_SESSIONS_REVOKED,
        actor_id=user_id,
        metadata={"closed": closed},
        ip=ip or None,
    )
    return closed
