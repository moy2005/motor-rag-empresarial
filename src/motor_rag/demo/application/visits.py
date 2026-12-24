"""Una cuenta temporal por visita (ADR 0042): con una compartida, cada quien vería las preguntas
de los demás."""

from datetime import datetime, timedelta
from uuid import UUID

import structlog
from django.db import DatabaseError

from motor_rag.access.api import (
    DepartmentRole,
    acting_as,
    departments_by_slug,
    ensure_role,
)
from motor_rag.audit.api import count_events, record_event, take_turns
from motor_rag.demo.domain.roles import (
    ENTERED,
    VISIT_LIFETIME,
    VISITS_PER_IP,
    VISITS_PER_IP_WINDOW,
    DemoFullError,
    DemoNotReadyError,
    DemoRole,
)
from motor_rag.identity.api import create_visitor, delete_visitor, ended_visits

logger = structlog.get_logger(__name__)
# Cada visita nueva borra hasta dos vencidas: siempre se borran más de las que llegan.
DELETED_PER_VISIT = 2


def enter(role: DemoRole, *, ip: str, now: datetime, daily_visits: int) -> UUID:
    """Crea la cuenta de la visita, con su rol de lectura."""
    departments = departments_by_slug(role.departments)
    if len(departments) != len(role.departments):
        raise DemoNotReadyError
    with take_turns("demo"):
        today = count_events(ENTERED, since=now - timedelta(days=1))
        recent = count_events(ENTERED, since=now - VISITS_PER_IP_WINDOW, ip=ip) if ip else 0
        if today >= daily_visits or recent >= VISITS_PER_IP:
            raise DemoFullError
        user_id = create_visitor(role.person, role.key, now + VISIT_LIFETIME)
        for department_id in departments.values():
            ensure_role(user_id, department_id, DepartmentRole.READER)
        record_event(ENTERED, actor_id=user_id, metadata={"role": role.key}, ip=ip or None)
    return user_id


def delete_ended(now: datetime) -> int:
    """Borra las visitas vencidas. Una falla aquí no debe impedir que alguien entre."""
    deleted = 0
    for user_id in ended_visits(now, DELETED_PER_VISIT):
        try:
            with acting_as(user_id):
                deleted += delete_visitor(user_id)
        except DatabaseError:
            logger.warning("demo_visit_not_deleted", exc_info=True)
    return deleted
