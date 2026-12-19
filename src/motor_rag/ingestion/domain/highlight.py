"""Dónde está una frase dentro de una página: en el texto y en la imagen (ADR 0022).

Se compara solo por letras y números, sin espacios, guiones ni signos: la limpieza del texto
unió palabras cortadas y quitó bordes de tabla, así que la frase no es idéntica a la página.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from motor_rag.ingestion.domain.pages import TextBox

# Si la frase completa no aparece (sigue en otra página), se marcan las líneas que contiene.
# Más corto que esto, una línea coincide por casualidad.
MIN_LINE_LETTERS = 8
# Dos cajas están en la misma línea si se enciman al menos así en vertical.
SAME_LINE = 0.5


@dataclass(frozen=True, slots=True)
class Area:
    """Rectángulo de 0 a 1 desde arriba a la izquierda."""

    x0: float
    y0: float
    x1: float
    y1: float


def letters_of(text: str) -> tuple[str, list[int]]:
    """Letras y números en minúsculas, y en qué posición del texto estaba cada uno."""
    kept: list[str] = []
    places: list[int] = []
    for place, char in enumerate(text):
        for folded in char.casefold():
            if folded.isalnum():
                kept.append(folded)
                places.append(place)
    return "".join(kept), places


def mark(text: str, passage: str) -> tuple[int, int] | None:
    """`text[inicio:fin]` es la frase, con sus espacios y signos; None si no está completa."""
    needle, _ = letters_of(passage)
    haystack, places = letters_of(text)
    at = haystack.find(needle) if needle else -1
    if at < 0:
        return None
    start, end = places[at], places[at + len(needle) - 1] + 1
    # El signo que cierra la frase también se marca.
    while end < len(text) and not text[end].isspace() and not text[end].isalnum():
        end += 1
    return start, end


def _inside(box: TextBox, near: Area) -> bool:
    x, y = (box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2
    return near.x0 <= x <= near.x1 and near.y0 <= y <= near.y1


def _slice(box: TextBox, first: int, last: int) -> Area:
    """La parte de la línea entre esos caracteres, como si todos midieran lo mismo."""
    width = box.x1 - box.x0
    size = max(1, len(box.text))
    return Area(box.x0 + width * first / size, box.y0, box.x0 + width * last / size, box.y1)


def _join(areas: list[Area]) -> tuple[Area, ...]:
    """Une los pedazos seguidos de una misma línea: así se resalta de corrido."""
    joined: list[Area] = []
    for area in areas:
        last = joined[-1] if joined else None
        if last is not None:
            shared = min(last.y1, area.y1) - max(last.y0, area.y0)
            height = min(last.y1 - last.y0, area.y1 - area.y0)
            if height > 0 and shared >= SAME_LINE * height and area.x0 >= last.x0:
                joined[-1] = Area(
                    last.x0, min(last.y0, area.y0), max(last.x1, area.x1), max(last.y1, area.y1)
                )
                continue
        joined.append(area)
    return tuple(joined)


def locate(
    boxes: Sequence[TextBox], passage: str, near: Area | None = None
) -> tuple[tuple[Area, ...], bool]:
    """Los rectángulos de la frase y si se encontró completa.

    Si la frase se repite en la página, gana la que está en la zona del fragmento (`near`).
    """
    needle, _ = letters_of(passage)
    if not needle:
        return (), False
    letters: list[str] = []
    owners: list[tuple[int, int]] = []  # de cada letra: su caja y su posición en ella
    for index, box in enumerate(boxes):
        kept, places = letters_of(box.text)
        letters.append(kept)
        owners.extend((index, place) for place in places)
    haystack = "".join(letters)
    found: list[int] = []
    at = haystack.find(needle)
    while at >= 0:
        found.append(at)
        at = haystack.find(needle, at + 1)
    if found:
        start = next(
            (at for at in found if near is not None and _inside(boxes[owners[at][0]], near)),
            found[0],
        )
        limits: dict[int, tuple[int, int]] = {}
        for index, place in owners[start : start + len(needle)]:
            first, _ = limits.get(index, (place, place))
            limits[index] = (first, place)
        return (
            _join([_slice(boxes[i], first, last + 1) for i, (first, last) in limits.items()]),
            True,
        )
    partial = [
        Area(box.x0, box.y0, box.x1, box.y1)
        for box, kept in zip(boxes, letters, strict=True)
        if len(kept) >= MIN_LINE_LETTERS and kept in needle and (near is None or _inside(box, near))
    ]
    return _join(partial), False
