"""Cómo se muestra la neurona de abstención en el panel de calidad (ADR 0031)."""

OUTCOME_LABELS: dict[str, str] = {
    "running": "En curso",
    "activated": "Mejoró: ya la usa la búsqueda",
    "kept": "No mejoró: se quedó la anterior",
    "not_enough": "Faltan votos útiles",
    "failed": "No se pudo terminar",
}


def outcome_label(outcome: str) -> str:
    return OUTCOME_LABELS.get(outcome, outcome)
