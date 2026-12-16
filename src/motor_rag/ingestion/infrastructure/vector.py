"""Columna `vector(n)` de pgvector sin dependencias extra: se envía y se lee como texto
«[0.1,0.2,...]», que PostgreSQL convierte solo."""

from typing import Any

from django.db import models


class VectorField(models.Field[list[float], list[float]]):
    description = "Vector de pgvector"

    def __init__(self, *args: Any, dimensions: int, **kwargs: Any) -> None:
        self.dimensions = dimensions
        super().__init__(*args, **kwargs)

    def deconstruct(self) -> Any:
        name, path, args, kwargs = super().deconstruct()
        kwargs["dimensions"] = self.dimensions
        return name, path, args, kwargs

    def db_type(self, connection: Any) -> str:  # noqa: ARG002
        return f"vector({self.dimensions})"

    def get_prep_value(self, value: Any) -> str | None:
        if value is None:
            return None
        return "[" + ",".join(repr(float(v)) for v in value) + "]"

    def from_db_value(self, value: str | None, *_: Any) -> list[float] | None:
        if value is None:
            return None
        return [float(v) for v in value.strip("[]").split(",")]
