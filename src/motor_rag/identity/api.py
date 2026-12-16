"""Interfaz pública del módulo. Otros módulos solo importan desde aquí."""

from collections.abc import Iterable
from uuid import UUID

from motor_rag.identity.domain.roles import PlatformRole
from motor_rag.identity.infrastructure.models import User, normalize_email

__all__ = ["PlatformRole", "names_by_id", "platform_role_of", "user_id_by_email"]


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
