"""Vectores de texto: qué modelo los produce y qué puede fallar al pedirlos."""

import math
from dataclasses import dataclass

# Todos los vectores se guardan como vector(1024) (ADR 0003).
DIMENSIONS = 1024


@dataclass(frozen=True, slots=True)
class EmbeddingModel:
    provider: str
    name: str
    dimensions: int = DIMENSIONS


class AIError(Exception):
    """Falla al pedir algo a la IA."""


class AIUnavailableError(AIError):
    """Red, límite por minuto o error del proveedor: vale la pena reintentar en un rato."""


class AIQuotaExceededError(AIError):
    """Se agotó la cuota diaria. Reintentar antes de que se renueve solo gasta intentos."""


class AINotConfiguredError(AIError):
    """Faltan las credenciales del proveedor."""


class AIResponseError(AIError):
    """El proveedor respondió algo que no se puede usar: otro número de vectores o dimensiones."""


def check_vectors(vectors: list[list[float]], texts: int, model: EmbeddingModel) -> None:
    if len(vectors) != texts:
        raise AIResponseError(f"{len(vectors)} vectores para {texts} textos")
    for vector in vectors:
        if len(vector) != model.dimensions or not all(math.isfinite(v) for v in vector):
            raise AIResponseError(f"vector inválido de {len(vector)} dimensiones")
