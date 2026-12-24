"""Interfaz pública del módulo. Otros módulos solo importan desde aquí."""

from collections.abc import Iterable
from uuid import UUID

from motor_rag.identity.domain.roles import PlatformRole
from motor_rag.identity.infrastructure.models import User, normalize_email
from motor_rag.identity.infrastructure.visits import (
    VisitInfo,
    create_visitor,
    delete_visitor,
    ended_visits,
    spend_visit_question,
    start_session,
    visit_of,
)

__all__ = [
    "PlatformRole",
    "VisitInfo",
    "create_visitor",
    "delete_visitor",
    "ended_visits",
    "ensure_person",
    "names_by_id",
    "platform_role_of",
    "spend_visit_question",
    "start_session",
    "user_id_by_email",
    "visit_of",
]


def platform_role_of(user_id: UUID) -> PlatformRole | None:
    """Rol de plataforma de una persona activa; `None` si no existe o está inactiva."""
    role = (
        User.objects.filter(id=user_id, is_active=True)
        .values_list("platform_role", flat=True)
        .first()
    )
    return PlatformRole(role) if role else None


def names_by_id(user_ids: Iterable[UUID]) -> dict[UUID, str]:
    """Nombre y correo para mostrar quién hizo algo, aunque la persona ya esté inactiva."""
    rows = User.objects.filter(id__in=set(user_ids)).values_list("id", "full_name", "email")
    return {user_id: f"{name} <{email}>" for user_id, name, email in rows}


def user_id_by_email(email: str) -> UUID | None:
    return User.objects.filter(email=normalize_email(email)).values_list("id", flat=True).first()


def ensure_person(email: str, full_name: str) -> UUID:
    """Para cargar datos de prueba: la persona con ese correo, o una nueva sin contraseña.

    Sin contraseña nadie puede entrar con ella hasta que un administrador la invite.
    """
    user_id = user_id_by_email(email)
    if user_id is not None:
        return user_id
    return User.objects.create_user(email, full_name, password=None).id
