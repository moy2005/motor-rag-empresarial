"""Respuesta escrita por el modelo (ADR 0023): leerla, comprobar sus citas y mostrarla.

El texto del modelo no es de confianza. Se lee como texto simple, sin HTML, Markdown ni
enlaces, y solo se conservan los números de cita de pasajes que de verdad se le enviaron.
"""

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from motor_rag.chat.domain.prompts import NOT_FOUND

# El modelo a veces escribe 【1】, [1, 2] o [1†L3] en vez de [1][2].
# También usa guiones y espacios que no se cortan («RH\u201111»), que no coincidirían con los del
# documento.
_ODD = str.maketrans(
    {"【": "[", "】": "]"}
    | dict.fromkeys("\u2010\u2011", "-")
    | dict.fromkeys("\u00a0\u2007\u2009\u202f", " ")
)
# «41 500» con un espacio que no se corta: en el documento dice «41,500». Un teléfono
# («800 555 0142») tiene más dígitos alrededor y se deja igual.
_FIXED_SPACE = re.compile(r"[\u00a0\u2007\u2009\u202f]")
_THOUSANDS = re.compile(rf"(?<!\d)(?<!\d\s)\d{{1,3}}(?:{_FIXED_SPACE.pattern}\d{{3}})+(?!\s?\d)")
_SENTINEL = re.compile(rf"\[?{NOT_FOUND}\]?")
_GROUP = re.compile(r"\[\s*(\d{1,2}(?:\s*[,;y]\s*\d{1,2})*)(?:†[^\]]*)?\s*\]")
_MARK = re.compile(r"\[(\d{1,2})\]")
_EMPHASIS = re.compile(r"(\*\*|__|`)(?=\S)(.+?)(?<=\S)\1")
_HEADING = re.compile(r"^#{1,6}\s+", re.MULTILINE)
_ITEM = re.compile(r"^\s*(?:[-•*]|\d{1,2}[.)])\s+")
_SENTENCE = re.compile(r"(?<=[.!?…])((?:\s*\[\d{1,2}\])*)\s+(?=[\"«¿¡(]?[A-ZÁÉÍÓÚÑ0-9])|\n+")
_FIGURE = re.compile(r"\d[\d.,:/-]*")
# Mientras llega el texto, una cita a medias («[1») no se muestra.
_UNFINISHED = re.compile(r"[\[【][^\]】]*$")


def normalize(raw: str) -> str:
    """Texto simple con las citas siempre como [n]."""
    text = unicodedata.normalize("NFC", raw)
    text = _THOUSANDS.sub(lambda m: _FIXED_SPACE.sub(",", m[0]), text).translate(_ODD)
    text = _GROUP.sub(lambda m: "".join(f"[{int(n)}]" for n in re.findall(r"\d+", m[1])), text)
    text = _EMPHASIS.sub(r"\2", _HEADING.sub("", _SENTINEL.sub("", text)))
    text = re.sub(r"[ \t]+(?=(?:\[\d{1,2}\])+)", "", text)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+", " ", text)).strip()


def is_not_found(raw: str) -> bool:
    """Solo escribió el aviso de que los pasajes no responden."""
    return NOT_FOUND in raw and not _MARK.search(normalize(raw))


def preview(raw: str) -> str:
    """Lo que ya se puede mostrar de un texto que sigue llegando, sin citas: todavía no están
    comprobadas."""
    if NOT_FOUND.startswith(raw.strip()[: len(NOT_FOUND)]):
        return ""  # podría ser el aviso de que no encontró nada
    return _MARK.sub("", normalize(_UNFINISHED.sub("", raw))).replace("**", "")


@dataclass(frozen=True, slots=True)
class Claim:
    """Una oración de la respuesta con los pasajes que dice citar."""

    start: int
    end: int
    text: str  # sin las citas
    marks: tuple[int, ...]

    @property
    def is_filler(self) -> bool:
        """«Sí.» o «Para pedirlo:» no afirman nada por sí solos: no llevan cita."""
        return self.text.endswith(":") or (not self.marks and len(self.text.split()) < 3)


def claims(text: str) -> list[Claim]:
    found = []
    start = 0
    for match in [*_SENTENCE.finditer(text), None]:
        # Las citas escritas después del punto son de esa oración.
        end = (match.end(1) if match[1] is not None else match.start()) if match else len(text)
        piece = text[start:end]
        plain = _ITEM.sub("", _MARK.sub("", piece)).strip()
        if plain:
            marks = tuple(dict.fromkeys(int(n) for n in _MARK.findall(piece)))
            found.append(Claim(start, end, plain, marks))
        if match:
            start = match.end()
    return found


def with_marks(text: str, found: Sequence[Claim], marks: Sequence[tuple[int, ...]]) -> str:
    """El texto con las citas de cada oración cambiadas por `marks`, al final de la oración."""
    pieces = []
    at = 0
    for claim, numbers in zip(found, marks, strict=True):
        plain = _MARK.sub("", text[claim.start : claim.end]).rstrip()
        pieces += [text[at : claim.start], plain, *(f"[{n}]" for n in numbers)]
        at = claim.end
    return "".join(pieces) + _MARK.sub("", text[at:])


def figures(text: str) -> frozenset[str]:
    """Cifras y códigos con números, sin separadores: «2,200» y «2200» son lo mismo."""
    return frozenset(re.sub(r"\D", "", m) for m in _FIGURE.findall(text))


def unsupported_figures(claim: Claim, evidence: Sequence[str]) -> frozenset[str]:
    """Cifras de la oración que no aparecen en ningún texto de respaldo."""
    known = frozenset(f for text in evidence for f in figures(text))
    return figures(claim.text) - known


@dataclass(frozen=True, slots=True)
class Part:
    """Un pedazo para mostrar: texto, o una cita si `marker` no es None."""

    text: str = ""
    marker: int | None = None


@dataclass(frozen=True, slots=True)
class Block:
    items: tuple[tuple[Part, ...], ...]
    is_list: bool = False


def _parts(line: str) -> tuple[Part, ...]:
    parts: list[Part] = []
    at = 0
    for match in _MARK.finditer(line):
        if match.start() > at:
            parts.append(Part(text=line[at : match.start()]))
        parts.append(Part(marker=int(match[1])))
        at = match.end()
    if at < len(line):
        parts.append(Part(text=line[at:]))
    return tuple(parts)


def blocks(text: str) -> tuple[Block, ...]:
    """Párrafos y listas."""
    found: list[Block] = []
    for line in text.split("\n"):
        if not line.strip():
            continue
        is_item = _ITEM.match(line) is not None
        parts = _parts(_ITEM.sub("", line).strip())
        if is_item and found and found[-1].is_list:
            found[-1] = Block((*found[-1].items, parts), is_list=True)
        else:
            found.append(Block((parts,), is_list=is_item))
    return tuple(found)
