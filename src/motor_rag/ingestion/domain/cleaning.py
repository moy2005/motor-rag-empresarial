"""Limpieza del texto extraído: quita encabezados y pies repetidos y números de página, y une
las palabras cortadas por guion al final de una línea (PLAN, Ingesta, paso 4)."""

import math
import re
from collections import Counter
from dataclasses import dataclass

from motor_rag.ingestion.domain.pages import ExtractedPage

# Una línea que aparece en el borde de al menos esta fracción de páginas es encabezado o pie.
REPEATED_SHARE = 0.5
MIN_PAGES_FOR_REPEATS = 3
EDGE_LINES = 2

# «7», «- 7 -», «Pág. 7», «7 de 40». Tres cifras como máximo: «2025» suele ser un año.
_PAGE_NUMBER = re.compile(
    r"^\s*(?:p[aá]g(?:ina)?\.?\s*)?[-\u2013]?\s*\d{1,3}\s*[-\u2013]?\s*(?:(?:de|/)\s*\d{1,4})?\s*$",
    re.IGNORECASE,
)
HYPHENATED = re.compile(r"(\w)-\n(?=[a-záéíóúüñ])")
# El renglón de guiones de una tabla: no dice nada, así que no cuenta como borde.
_TABLE_RULE = re.compile(r"^\|(?: --- \|)+$")
_SPACES = re.compile(r"[ \t\u00a0]+")


@dataclass(frozen=True, slots=True)
class CleanPage:
    number: int
    text: str
    method: str


def signature(line: str) -> str:
    """Igual para «Página 3» y «Página 4»: los números no distinguen un encabezado."""
    return re.sub(r"\d+", "#", _SPACES.sub(" ", line.strip().lower()))


def _edge_indexes(lines: list[str]) -> set[int]:
    filled = [
        index for index, line in enumerate(lines) if line.strip() and not _TABLE_RULE.match(line)
    ]
    return set(filled[:EDGE_LINES] + filled[-EDGE_LINES:])


def repeated_edges(pages: list[list[str]]) -> set[str]:
    if len(pages) < MIN_PAGES_FOR_REPEATS:
        return set()
    seen = Counter(
        sig for lines in pages for sig in {signature(lines[i]) for i in _edge_indexes(lines)}
    )
    needed = max(MIN_PAGES_FOR_REPEATS, math.ceil(REPEATED_SHARE * len(pages)))
    return {sig for sig, count in seen.items() if count >= needed and sig}


def clean(pages: list[ExtractedPage]) -> list[CleanPage]:
    split = [page.text.split("\n") for page in pages]
    repeated = repeated_edges(split)
    result = []
    for page, lines in zip(pages, split, strict=True):
        edges = _edge_indexes(lines)
        kept = [
            _SPACES.sub(" ", line).strip()
            for index, line in enumerate(lines)
            if index not in edges or not (_PAGE_NUMBER.match(line) or signature(line) in repeated)
        ]
        # Si el encabezado de la página era una tabla, se va completo.
        kept = [
            line
            for above, line in zip(["", *kept], kept, strict=False)
            if above.startswith("|") or not _TABLE_RULE.match(line)
        ]
        text = HYPHENATED.sub(r"\1", "\n".join(kept))
        result.append(CleanPage(page.number, text.strip("\n"), page.method))
    return result
