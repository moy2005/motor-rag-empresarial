"""Entrena la neurona de abstención (ADR 0020 y 0031): con las señales de una evaluación o
con los votos «¿Te sirvió?».

Descenso de gradiente con regularización L2, en Python puro: son 100 ejemplos y tres
señales. Determinista: los mismos datos dan los mismos pesos.

El umbral se elige con validación dejando uno fuera: cada pregunta se califica con un modelo
que no la vio. Se toma el umbral que más preguntas sin respuesta detecta sin pasar de 5 % de
falsas alarmas entre las que sí tienen respuesta. El modelo final se entrena con todas.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from motor_rag.retrieval.domain.abstention import FEATURES as ABSTENTION_FEATURES
from motor_rag.retrieval.domain.abstention import AbstentionModel, sigmoid

L2 = 0.1
STEPS = 500
RATE = 0.5
MAX_FALSE_SHARE = 0.05


class TrainingError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Example:
    signals: Mapping[str, Any]
    unanswerable: bool


@dataclass(frozen=True, slots=True)
class Validation:
    """Lo que logró con preguntas que no vio al entrenar."""

    caught: int  # sin respuesta, detectadas
    unanswerable: int
    false_alarms: int  # con respuesta, marcadas como sin respuesta
    answerable: int
    auc: float  # probabilidad de puntuar más alto una sin respuesta que una con respuesta


def _fit(
    rows: Sequence[Sequence[float]], labels: Sequence[bool]
) -> tuple[tuple[float, ...], tuple[float, ...], list[float], float]:
    columns = list(zip(*rows, strict=True))
    mean = tuple(sum(c) / len(c) for c in columns)
    scale = tuple(
        math.sqrt(sum((v - m) ** 2 for v in c) / len(c)) or 1.0
        for c, m in zip(columns, mean, strict=True)
    )
    normal = [[(v - m) / s for v, m, s in zip(r, mean, scale, strict=True)] for r in rows]
    weights = [0.0] * len(mean)
    bias = 0.0
    count = len(rows)
    for _ in range(STEPS):
        grad = [L2 * w for w in weights]
        grad_bias = 0.0
        for x, label in zip(normal, labels, strict=True):
            error = sigmoid(sum(w * v for w, v in zip(weights, x, strict=True)) + bias) - label
            for j, v in enumerate(x):
                grad[j] += error * v / count
            grad_bias += error / count
        weights = [w - RATE * g for w, g in zip(weights, grad, strict=True)]
        bias -= RATE * grad_bias
    return mean, scale, weights, bias


def _model(
    embedding_model: str,
    features: tuple[str, ...],
    rows: Sequence[Sequence[float]],
    labels: Sequence[bool],
    threshold: float,
) -> AbstentionModel:
    mean, scale, weights, bias = _fit(rows, labels)
    return AbstentionModel(embedding_model, features, mean, scale, tuple(weights), bias, threshold)


def _auc(positive: Sequence[float], negative: Sequence[float]) -> float:
    pairs = [(p > n) + 0.5 * (p == n) for p in positive for n in negative]
    return sum(pairs) / len(pairs)


def choose_threshold(scores: Sequence[float], labels: Sequence[bool]) -> tuple[float, int, int]:
    """(umbral, detectadas, falsas alarmas). Entre los que respetan el tope de falsas alarmas,
    el que más detecta; si empatan, el más alto."""
    allowed = math.floor(MAX_FALSE_SHARE * sum(1 for label in labels if not label))
    best: tuple[int, float, int] | None = None
    for candidate in sorted(set(scores)):
        caught = sum(1 for s, label in zip(scores, labels, strict=True) if label and s >= candidate)
        false = sum(
            1 for s, label in zip(scores, labels, strict=True) if not label and s >= candidate
        )
        if false <= allowed and caught > 0 and (best is None or caught >= best[0]):
            best = (caught, candidate, false)
    if best is None:
        raise TrainingError("ningún umbral detecta algo sin pasar el tope de falsas alarmas")
    caught, threshold, false = best
    # Entre dos calificaciones vecinas: un poco abajo del puntaje elegido, nunca 0 ni 1.
    return min(max(threshold - 1e-6, 1e-6), 1 - 1e-6), caught, false


def train(
    examples: Sequence[Example],
    embedding_model: str,
    features: tuple[str, ...] = ABSTENTION_FEATURES,
) -> tuple[AbstentionModel, Validation]:
    """`embedding_model`: el de las señales («proveedor/nombre»); la búsqueda solo usa la
    neurona con ese mismo modelo."""
    labels = [e.unanswerable for e in examples]
    if sum(labels) < 5 or len(labels) - sum(labels) < 5:
        raise TrainingError("hacen falta al menos 5 preguntas con respuesta y 5 sin respuesta")
    rows = [[float(e.signals[name]) for name in features] for e in examples]
    scores = []
    for i in range(len(rows)):
        held_out = _model(
            embedding_model, features, rows[:i] + rows[i + 1 :], labels[:i] + labels[i + 1 :], 0.5
        )
        scores.append(held_out.probability(dict(zip(features, rows[i], strict=True))))
    threshold, caught, false = choose_threshold(scores, labels)
    positive = [s for s, label in zip(scores, labels, strict=True) if label]
    negative = [s for s, label in zip(scores, labels, strict=True) if not label]
    validation = Validation(
        caught=caught,
        unanswerable=len(positive),
        false_alarms=false,
        answerable=len(negative),
        auc=_auc(positive, negative),
    )
    return _model(embedding_model, features, rows, labels, threshold), validation


def measure(model: AbstentionModel, examples: Sequence[Example]) -> Validation:
    """Cómo le va a una neurona ya entrenada con esos ejemplos, con su propio umbral."""
    scores = [model.probability(e.signals) for e in examples]
    labels = [e.unanswerable for e in examples]
    positive = [s for s, label in zip(scores, labels, strict=True) if label]
    negative = [s for s, label in zip(scores, labels, strict=True) if not label]
    if not positive or not negative:
        raise TrainingError("hacen falta preguntas con y sin respuesta para medir")
    return Validation(
        caught=sum(1 for s in positive if s >= model.threshold),
        unanswerable=len(positive),
        false_alarms=sum(1 for s in negative if s >= model.threshold),
        answerable=len(negative),
        auc=_auc(positive, negative),
    )


def improves(candidate: Validation, current: Validation | None) -> bool:
    """La nueva reemplaza a la actual solo si separa mejor (AUC más alto) sin pasar el tope de
    falsas alarmas (ADR 0031). Sin neurona actual, la línea base es no abstenerse: AUC 0.5."""
    allowed = math.floor(MAX_FALSE_SHARE * candidate.answerable)
    baseline = current.auc if current is not None else 0.5
    return candidate.false_alarms <= allowed and candidate.auc > baseline
