"""Cómo se muestra un fragmento en la lista: un extracto alrededor de lo buscado."""

import re
import unicodedata
from dataclasses import dataclass

_WORD = re.compile(r"\w+", re.UNICODE)
MIN_TERM = 4


def _fold(text: str) -> str:
    """Minúsculas sin acentos, con la misma longitud que el original."""
    return "".join(unicodedata.normalize("NFD", char)[0].casefold()[:1] or char for char in text)


@dataclass(frozen=True, slots=True)
class Excerpt:
    text: str
    cut_start: bool  # hay texto antes
    cut_end: bool  # hay texto después


def _terms(query: str) -> list[str]:
    """Raíces aproximadas de las palabras largas: «vacaciones» también encuentra «vacacional»."""
    found = []
    for word in _WORD.findall(_fold(query)):
        if len(word) >= MIN_TERM:
            stem = word[: max(MIN_TERM, len(word) - 2)]
            if stem not in found:
                found.append(stem)
    return found


def excerpt(content: str, query: str, width: int = 320) -> Excerpt:
    """La ventana de `width` caracteres con más palabras distintas de la búsqueda.

    Corta en espacios, nunca a media palabra. Si nada coincide, el inicio del fragmento.
    """
    text = " ".join(content.split())
    if len(text) <= width:
        return Excerpt(text, cut_start=False, cut_end=False)
    folded = _fold(text)
    terms = _terms(query)
    hits = sorted(
        (match.start(), term)
        for term in terms
        for match in re.finditer(r"\b" + re.escape(term), folded)
    )
    best, best_count = 0, 0
    for position, _ in hits:
        start = max(0, position - width // 4)
        count = len({term for at, term in hits if start <= at < start + width - 20})
        if count > best_count:
            best, best_count = start, count
    start = best
    if start > 0:
        space = text.find(" ", start)
        start = space + 1 if 0 <= space < start + 30 else start
    end = min(len(text), start + width)
    if end < len(text):
        space = text.rfind(" ", start, end)
        end = space if space > start else end
    return Excerpt(text[start:end].strip(), cut_start=start > 0, cut_end=end < len(text))


def pages_label(pages: tuple[int, ...]) -> str:
    """«Página 3», «Páginas 3 y 4», «Páginas 3 a 5»; vacío si no se sabe."""
    if not pages:
        return ""
    if len(pages) == 1:
        return f"Página {pages[0]}"
    if len(pages) == 2 and pages[1] == pages[0] + 1:
        return f"Páginas {pages[0]} y {pages[1]}"
    return f"Páginas {pages[0]} a {pages[-1]}"
