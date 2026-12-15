from enum import StrEnum


class PlatformRole(StrEnum):
    """Rol en toda la plataforma. Los roles por departamento viven en `access`."""

    MEMBER = "member"
    ADMIN = "admin"
    AUDITOR = "auditor"
