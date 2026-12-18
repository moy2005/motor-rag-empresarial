"""¿Algún pasaje responde? Una neurona sobre las señales de la búsqueda (ADR 0020).

Es una regresión logística: cada señal se normaliza, se multiplica por su peso y la suma pasa
por una sigmoide. El resultado es la probabilidad de que **ningún** pasaje responda. Los pesos
se entrenan fuera de la aplicación con la evaluación (`entrenar_abstencion`) y aquí solo se
leen: unos cuantos números, sin librerías.

Solo decide si hubo búsqueda por significado con el mismo modelo de vectores con que se
entrenó: con otro, los parecidos no son comparables; sin la IA, las señales no alcanzan.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from motor_rag.retrieval.domain.signals import Signals

# El parecido del mejor pasaje, cuánto le gana al segundo y la fuerza de las palabras.
# Con 100 preguntas, más señales aprendían ruido (ADR 0020).
FEATURES = ("semantic_top", "semantic_gap", "lexical_top")


class AbstentionModelError(ValueError):
    pass


def sigmoid(value: float) -> float:
    if value >= 0:
        return 1 / (1 + math.exp(-value))
    exponent = math.exp(value)
    return exponent / (1 + exponent)


@dataclass(frozen=True, slots=True)
class AbstentionModel:
    embedding_model: str  # «proveedor/nombre» con que se midieron las señales
    features: tuple[str, ...]
    mean: tuple[float, ...]
    scale: tuple[float, ...]
    weights: tuple[float, ...]
    bias: float
    threshold: float

    def __post_init__(self) -> None:
        size = len(self.features)
        if not size or any(len(v) != size for v in (self.mean, self.scale, self.weights)):
            raise AbstentionModelError("cada señal necesita su media, escala y peso")
        if unknown := set(self.features) - set(Signals.__dataclass_fields__):
            raise AbstentionModelError(f"señales desconocidas: {', '.join(sorted(unknown))}")
        if any(s <= 0 for s in self.scale) or not 0 < self.threshold < 1:
            raise AbstentionModelError("escala positiva y umbral entre 0 y 1")
        if not all(math.isfinite(v) for v in (*self.mean, *self.weights, self.bias)):
            raise AbstentionModelError("números no finitos")

    def probability(self, signals: Mapping[str, Any]) -> float:
        """Probabilidad de que ningún pasaje responda."""
        total = self.bias
        for name, mean, scale, weight in zip(
            self.features, self.mean, self.scale, self.weights, strict=True
        ):
            total += weight * (float(signals[name]) - mean) / scale
        return sigmoid(total)

    def abstains(self, signals: Signals, embedding_model: str) -> bool:
        if not signals.semantic or embedding_model != self.embedding_model:
            return False
        return self.probability(signals.as_dict()) >= self.threshold

    def to_dict(self) -> dict[str, Any]:
        return {
            "modelo_de_vectores": self.embedding_model,
            "senales": list(self.features),
            "media": list(self.mean),
            "escala": list(self.scale),
            "pesos": list(self.weights),
            "sesgo": self.bias,
            "umbral": self.threshold,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "AbstentionModel":
        try:
            return cls(
                embedding_model=str(data["modelo_de_vectores"]),
                features=tuple(str(f) for f in data["senales"]),
                mean=tuple(float(v) for v in data["media"]),
                scale=tuple(float(v) for v in data["escala"]),
                weights=tuple(float(v) for v in data["pesos"]),
                bias=float(data["sesgo"]),
                threshold=float(data["umbral"]),
            )
        except (KeyError, TypeError, ValueError) as error:
            raise AbstentionModelError(f"pesos ilegibles: {error}") from error
