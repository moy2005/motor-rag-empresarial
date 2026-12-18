"""Pesos de la neurona de abstención (ADR 0020). Los escribe `entrenar_abstencion`."""

import json
from functools import cache
from pathlib import Path

from motor_rag.retrieval.domain.abstention import AbstentionModel

WEIGHTS = Path(__file__).with_name("abstencion.json")


@cache
def abstention_model() -> AbstentionModel | None:
    """None si todavía no hay pesos: la búsqueda nunca se abstiene."""
    try:
        data = json.loads(WEIGHTS.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    return AbstentionModel.from_dict(data["modelo"])
