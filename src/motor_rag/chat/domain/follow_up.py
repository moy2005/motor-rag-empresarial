"""Preguntas de seguimiento: «¿y en el quinto año?» no se entiende sin la anterior (ADR 0023).

Solo se llama al modelo cuando la pregunta parece depender de las anteriores. Al modelo le
llegan únicamente las preguntas de la persona: nunca las respuestas, que tienen contenido de
documentos que quizá ya no puede leer.
"""

import re
from collections.abc import Sequence

from motor_rag.chat.domain.conversation import MAX_QUESTION

HISTORY = 3  # cuántas preguntas anteriores se toman en cuenta
SHORT = 5  # una pregunta de hasta estas palabras casi siempre se apoya en la anterior

_OPENING = re.compile(r"^[¿¡\s]*(?:y|e|o|pero|entonces|adem[aá]s|tambi[eé]n|ni)\b", re.IGNORECASE)
_POINTING = re.compile(
    r"\b(?:es[eao]s?|est[eao]s?|ello|ellos|ellas|ah[ií]|all[ií]|lo mismo|el mismo|la misma|"
    r"el anterior|la anterior|lo anterior|dicho|dicha)\b",
    re.IGNORECASE,
)
_QUOTES = "\"'«»“”` "


def looks_like_follow_up(question: str) -> bool:
    return (
        len(re.findall(r"\w+", question)) <= SHORT
        or _OPENING.search(question) is not None
        or _POINTING.search(question) is not None
    )


def clean_rewrite(raw: str) -> str | None:
    """La pregunta reescrita, o None si el modelo devolvió otra cosa."""
    lines = [line.strip(_QUOTES) for line in raw.splitlines() if line.strip(_QUOTES)]
    if len(lines) != 1 or len(lines[0]) > MAX_QUESTION:
        return None
    return lines[0]


def joined(previous: Sequence[str], question: str) -> str:
    """Sin el modelo: la pregunta anterior y la nueva, juntas, si caben en una búsqueda."""
    text = f"{previous[-1]} {question}" if previous else question
    return text if len(text) <= MAX_QUESTION else question
