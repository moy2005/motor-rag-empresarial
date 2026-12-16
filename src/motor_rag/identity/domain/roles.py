from enum import StrEnum


class PlatformRole(StrEnum):
    """Rol en toda la plataforma. Los roles por departamento viven en `access`."""

    MEMBER = "member"
    ADMIN = "admin"
    AUDITOR = "auditor"

    @property
    def label(self) -> str:
        return {"member": "Miembro", "admin": "Administrador", "auditor": "Auditor"}[self.value]
