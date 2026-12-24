"""Cuentas temporales de la demo (ADR 0042). No tienen contraseña ni correo que reciba algo."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from django.conf import settings
from django.contrib.auth import login
from django.db.models import F
from django.http import HttpRequest

from motor_rag.identity.infrastructure.models import User, Visit
from motor_rag.identity.infrastructure.sessions import IP_KEY, USER_AGENT_KEY
from motor_rag.shared.domain.ids import uuid7


@dataclass(frozen=True, slots=True)
class VisitInfo:
    role: str
    ends_at: datetime


def start_session(request: HttpRequest, user_id: UUID, *, ip: str, user_agent: str) -> None:
    user = User.objects.get(id=user_id)
    login(request, user, backend=settings.AUTHENTICATION_BACKENDS[0])
    request.session[IP_KEY] = ip or None
    request.session[USER_AGENT_KEY] = user_agent


def create_visitor(full_name: str, role: str, ends_at: datetime) -> UUID:
    # «.invalid» está reservado: ningún correo llega, tampoco el de recuperar la contraseña.
    user = User.objects.create_user(f"visita-{uuid7().hex}@demo.invalid", full_name, password=None)
    Visit.objects.create(user=user, role=role, ends_at=ends_at)
    return user.id


def visit_of(user_id: UUID) -> VisitInfo | None:
    """`None` si es una cuenta normal."""
    row = Visit.objects.filter(user_id=user_id).values_list("role", "ends_at").first()
    return VisitInfo(*row) if row else None


def spend_visit_question(user_id: UUID, limit: int) -> bool:
    """Cuenta una pregunta; `False` si ya no le quedan. En una sola consulta: varias peticiones a
    la vez no pasan del límite."""
    rows = Visit.objects.filter(user_id=user_id, questions__lt=limit)
    return rows.update(questions=F("questions") + 1) == 1


def ended_visits(now: datetime, limit: int) -> list[UUID]:
    rows = Visit.objects.filter(ends_at__lte=now).order_by("ends_at")
    return list(rows.values_list("user_id", flat=True)[:limit])


def delete_visitor(user_id: UUID) -> bool:
    """Borra la cuenta con sus sesiones, conversaciones y votos. Nunca toca una cuenta normal.

    Se llama actuando como esa persona: si no, RLS esconde sus conversaciones y la base rechaza
    el borrado."""
    visit = Visit.objects.select_for_update(skip_locked=True).filter(user_id=user_id).first()
    if visit is None:
        return False
    User.objects.get(id=user_id).delete()
    return True
