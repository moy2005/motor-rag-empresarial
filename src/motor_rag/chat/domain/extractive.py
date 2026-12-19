"""Respuesta extractiva (ADR 0021): las frases que mejor responden, sin generar texto.

Se corta cada pasaje en frases y se ordenan por parecido con la pregunta: el de sus vectores
(bge-m3), más un poco por compartir palabras. La frase se cita tal cual, con su posición en
el fragmento, para resaltarla en su contexto.
"""

import math
import re
import unicodedata
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import zip_longest

# Fin de frase seguido de algo que empieza otra, o un salto de línea (filas de tabla, viñetas).
_BREAK = re.compile(r"(?<=[.!?…;])[ \t]+(?=[\"«¿¡(]?[A-ZÁÉÍÓÚÑ0-9])|[ \t]*\n+[ \t]*")
_WORD = re.compile(r"\w+")
_TABLE_RULE = re.compile(r"^[\s|:\-+]*$")
_STOP = frozenset(
    [
        "que",
        "cual",
        "cuales",
        "como",
        "cuando",
        "cuanto",
        "cuantos",
        "cuanta",
        "cuantas",
        "donde",
        "quien",
        "quienes",
        "para",
        "por",
        "con",
        "sin",
        "una",
        "uno",
        "unos",
        "unas",
        "los",
        "las",
        "del",
        "las",
        "mis",
        "tus",
        "sus",
        "nos",
        "les",
        "ese",
        "esa",
        "esos",
        "esas",
        "este",
        "esta",
        "estos",
        "estas",
        "esto",
        "eso",
        "hay",
        "son",
        "tengo",
        "tiene",
        "tienen",
        "dice",
        "puedo",
        "debo",
        "hago",
        "pasa",
        "sirve",
        "sobre",
        "entre",
    ]
)

MIN_WORDS = 3  # «Artículo 4.» o un título suelto no responden nada
PASSAGES = 4  # de cuántos pasajes, los primeros de la búsqueda, se toman frases
QUOTES = 2  # la mejor frase y la mejor de otro pasaje
# Cuánto pesa compartir palabras frente al parecido de vectores. Con el corpus de evaluación,
# 0.2 pasó de 60 a 61 frases correctas de 75 (docs/evaluacion/fase-7.md).
LEXICAL_WEIGHT = 0.2


@dataclass(frozen=True, slots=True)
class Span:
    """Una frase de un pasaje: `content[start:end]` del fragmento."""

    passage: int  # posición del pasaje en la lista que se le dio
    start: int
    end: int
    text: str


def _cells(row: str) -> list[str]:
    return [cell.strip() for cell in row.removeprefix("|").removesuffix("|").split("|")]


def _clean(piece: str, header: Sequence[str] = ()) -> str:
    """Una fila de tabla sin bordes y con el nombre de sus columnas: «Alimentos · Nacional: 750
    pesos». La primera celda dice de qué es la fila y no lleva nombre."""
    if not piece.startswith("|"):
        return piece
    cells = _cells(piece)
    names = header if len(header) == len(cells) else [""] * len(cells)
    return " · ".join(
        f"{name}: {cell}" if index and name else cell
        for index, (name, cell) in enumerate(zip(names, cells, strict=True))
        if cell
    )


def _pieces(content: str) -> Iterator[tuple[int, int]]:
    """Dónde empieza y termina cada frase o renglón. Una fila de tabla no se corta."""
    start = 0
    for match in _BREAK.finditer(content):
        if "\n" not in match[0] and content.startswith("|", start):
            continue
        yield start, match.start()
        start = match.end()
    yield start, len(content)


def spans(content: str, passage: int = 0) -> list[Span]:
    """Frases de un fragmento con su posición. Omite títulos, encabezados y bordes de tabla, y
    frases cortas."""
    found = []
    header: list[str] = []
    pieces = [(start, content[start:end].strip()) for start, end in _pieces(content)]
    for (start, piece), (_, following) in zip_longest(pieces, pieces[1:], fillvalue=(0, "")):
        if not piece.startswith("|") or content[:start].endswith("\n\n"):
            header = []  # termina la tabla
        if piece.startswith("|") and following and _TABLE_RULE.match(following):
            header = _cells(piece)
            continue
        if piece and not piece.startswith("#") and not _TABLE_RULE.match(piece):
            text = _clean(piece, header)
            if len(_WORD.findall(text)) >= MIN_WORDS:
                offset = content.index(piece, start)
                found.append(Span(passage, offset, offset + len(piece), text))
    return found


def embedding_text(span: Span, section: str) -> str:
    """Lo que se convierte en vector: la frase con su sección. Una fila de tabla sola
    («3 años · 16 días») no se parece a la pregunta; con su título sí (60 contra 54 de 75)."""
    return f"{section}: {span.text}" if section else span.text


def words(text: str) -> frozenset[str]:
    """Palabras que distinguen: sin acentos ni mayúsculas, de tres letras o más."""
    plain = unicodedata.normalize("NFKD", text.lower())
    plain = "".join(char for char in plain if not unicodedata.combining(char))
    return frozenset(w for w in _WORD.findall(plain) if len(w) >= 3 and w not in _STOP)


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


@dataclass(frozen=True, slots=True)
class Pick:
    span: Span
    score: float
    similarity: float | None  # parecido de vectores; None si la IA no respondió


def rank(
    question: str,
    question_vector: Sequence[float] | None,
    candidates: Sequence[Span],
    vectors: Sequence[Sequence[float]] | None,
) -> list[Pick]:
    """Las frases de mayor a menor puntuación. Sin vectores, solo por palabras compartidas.
    Empate: la que aparece antes."""
    if vectors is not None and len(candidates) != len(vectors):
        raise ValueError("Cada frase necesita su vector.")
    asked = words(question)
    picks = []
    for index, span in enumerate(candidates):
        shared = len(asked & words(span.text)) / len(asked) if asked else 0.0
        similarity = (
            cosine(question_vector, vectors[index])
            if vectors is not None and question_vector is not None
            else None
        )
        score = (similarity or 0.0) + LEXICAL_WEIGHT * shared
        picks.append((index, Pick(span, score, similarity)))
    return [pick for _, pick in sorted(picks, key=lambda item: (-item[1].score, item[0]))]


def choose(ranked: Sequence[Pick], limit: int = QUOTES) -> list[Pick]:
    """La mejor frase y, después, la mejor de cada pasaje distinto, hasta `limit`.
    La segunda casi nunca hace falta, pero cuando la primera falla suele tener la respuesta."""
    chosen: list[Pick] = []
    for pick in ranked:
        if len(chosen) == limit:
            break
        if all(pick.span.passage != other.span.passage for other in chosen):
            chosen.append(pick)
    return chosen


def context(content: str, start: int, end: int) -> tuple[str, str, str]:
    """La frase citada con la anterior y la siguiente del mismo párrafo, para leerla en contexto."""
    paragraph_start = content.rfind("\n", 0, start) + 1
    paragraph_end = content.find("\n", end)
    paragraph_end = len(content) if paragraph_end == -1 else paragraph_end
    phrases = spans(content)
    inside = [s for s in phrases if paragraph_start <= s.start and s.end <= paragraph_end]
    before = next((s for s in reversed(inside) if s.end <= start), None)
    after = next((s for s in inside if s.start >= end), None)
    return (
        content[before.start : start].strip() if before else "",
        # Como se eligió: una fila de tabla lleva los nombres de sus columnas.
        next((s.text for s in phrases if (s.start, s.end) == (start, end)), content[start:end]),
        content[end : after.end].strip() if after else "",
    )
