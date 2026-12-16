"""Qué se guarda en la bitácora: quién hizo qué, sobre qué objeto y desde dónde."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from types import MappingProxyType
from uuid import UUID

from motor_rag.shared.domain.errors import DomainError

# "módulo.acción", por ejemplo "identity.login_failed" o "access.member_added".
ACTION_PATTERN = re.compile(r"^[a-z]+(\.[a-z_]+)+$")
MAX_ACTION_LENGTH = 80
MAX_OBJECT_TYPE_LENGTH = 40
MAX_OBJECT_ID_LENGTH = 64

# La bitácora la leen los auditores y se exporta: nunca guarda secretos ni contenido.
FORBIDDEN_METADATA_KEY_PARTS = (
    "password",
    "token",
    "secret",
    "otp",
    "code",
    "content",
    "question",
    "answer",
)

type MetadataValue = str | int | float | bool | None


class InvalidAuditEntryError(DomainError):
    code = "invalid_audit_entry"
    title = "El evento de auditoría no es válido."


@dataclass(frozen=True, slots=True)
class AuditEntry:
    action: str
    actor_id: UUID | None = None
    object_type: str = ""
    object_id: str = ""
    metadata: Mapping[str, MetadataValue] = field(default_factory=dict)
    ip: str | None = None

    def __post_init__(self) -> None:
        if len(self.action) > MAX_ACTION_LENGTH or not ACTION_PATTERN.match(self.action):
            raise InvalidAuditEntryError(f"Acción no válida: {self.action!r}.")
        if len(self.object_type) > MAX_OBJECT_TYPE_LENGTH:
            raise InvalidAuditEntryError("El tipo de objeto es demasiado largo.")
        if len(self.object_id) > MAX_OBJECT_ID_LENGTH:
            raise InvalidAuditEntryError("El identificador del objeto es demasiado largo.")
        if bool(self.object_type) != bool(self.object_id):
            raise InvalidAuditEntryError("El tipo y el identificador del objeto van juntos.")
        for key, value in self.metadata.items():
            if any(part in key.lower() for part in FORBIDDEN_METADATA_KEY_PARTS):
                raise InvalidAuditEntryError(f"La clave {key!r} no se puede guardar.")
            if not isinstance(value, str | int | float | bool | None):
                raise InvalidAuditEntryError(f"El valor de {key!r} debe ser simple.")
        # Copia de solo lectura: el evento no cambia después de crearse.
        object.__setattr__(self, "metadata", MappingProxyType(dict(self.metadata)))


@dataclass(frozen=True, slots=True)
class AuditFilter:
    """Filtros de consulta. `person_id` encuentra lo que hizo y lo que le hicieron."""

    action_prefix: str = ""
    person_id: UUID | None = None
    since: datetime | None = None
    until: datetime | None = None


@dataclass(frozen=True, slots=True)
class AuditRecord:
    id: int
    created_at: datetime
    actor_id: UUID | None
    action: str
    object_type: str
    object_id: str
    metadata: Mapping[str, MetadataValue]
    ip: str | None
