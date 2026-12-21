import re
import unicodedata
from dataclasses import dataclass

from motor_rag.shared.domain.errors import ConflictError, DomainError, NotFoundError

NAME_MAX_LENGTH = 80


class InvalidDepartmentNameError(DomainError):
    code = "invalid_department_name"
    title = "Escribe un nombre de entre 2 y 80 caracteres."
    status = 422


class DepartmentExistsError(ConflictError):
    code = "department_exists"
    title = "Ya existe un departamento con ese nombre."


class DepartmentNotFoundError(NotFoundError):
    """Inexistente, archivado o fuera del alcance de quien pregunta: la respuesta es la misma."""


class PersonNotFoundError(NotFoundError):
    code = "person_not_found"
    title = "No hay una cuenta activa con ese correo. Invítala primero."


class Actions:
    """Códigos de la bitácora para cambios de organización y acceso."""

    DEPARTMENT_CREATED = "access.department_created"
    DEPARTMENT_RULES_CHANGED = "access.department_rules_changed"
    DEPARTMENT_RENAMED = "access.department_renamed"
    DEPARTMENT_ARCHIVED = "access.department_archived"
    MEMBER_ADDED = "access.member_added"
    MEMBER_ROLE_CHANGED = "access.member_role_changed"
    MEMBER_REMOVED = "access.member_removed"


def clean_name(name: str) -> str:
    cleaned = " ".join(name.split())
    if not 2 <= len(cleaned) <= NAME_MAX_LENGTH:
        raise InvalidDepartmentNameError
    return cleaned


def slugify(name: str) -> str:
    """`Recursos Humanos` → `recursos-humanos`. Sin acentos ni signos."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")


# Cuántos días se guardan las conversaciones que citan documentos del departamento (ADR 0030).
# None: sin límite por este departamento.
RETENTION_CHOICES: tuple[int | None, ...] = (30, 90, 180, 365, None)


class InvalidRetentionError(DomainError):
    code = "invalid_retention"
    title = "Elige uno de los plazos de la lista."
    status = 422


@dataclass(frozen=True, slots=True)
class DepartmentRules:
    retention_days: int | None = None
    writing_allowed: bool = True

    def __post_init__(self) -> None:
        if self.retention_days not in RETENTION_CHOICES:
            raise InvalidRetentionError
