from enum import StrEnum


class DepartmentRole(StrEnum):
    """Rol de una persona dentro de un departamento. Cada uno incluye lo del anterior."""

    READER = "reader"
    EDITOR = "editor"
    MANAGER = "manager"

    @property
    def label(self) -> str:
        return {"reader": "Lector", "editor": "Editor", "manager": "Responsable"}[self.value]

    @property
    def rank(self) -> int:
        return list(DepartmentRole).index(self)

    def at_least(self, other: "DepartmentRole") -> bool:
        return self.rank >= other.rank


class Visibility(StrEnum):
    """Quién puede leer un documento, además de los accesos explícitos."""

    ORGANIZATION = "organization"
    DEPARTMENT = "department"
    RESTRICTED = "restricted"
