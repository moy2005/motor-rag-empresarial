"""Fragmentación por estructura: título, párrafo y oración (PLAN, Ingesta, paso 5).

- Un fragmento nunca pasa de `max_tokens` y no mezcla secciones distintas.
- Arranca con hasta `overlap_tokens` del final del anterior, si son de la misma sección.
- Una tabla no se parte si cabe; si no cabe, se parte por filas y cada parte repite el
  encabezado. Las de un PDF ya llegan escritas en Markdown (`tables.py`).
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from motor_rag.ingestion.domain.cleaning import CleanPage
from motor_rag.ingestion.domain.pages import ExtractionMethod, TextBox

HEADING_MAX_CHARS = 90


def default_profile() -> "ChunkingProfile":
    """Unos 500 tokens con 75 de solapamiento (PLAN). La fase 6 compara otros tamaños."""
    return ChunkingProfile("structure-v1", 500, 75, "bge-m3@5617a9f")


_MD_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_MD_TABLE = re.compile(r"^\s*\|.*\|\s*$")
_MD_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{3,}")
# Títulos numerados o con palabra clave: «1. Objetivo», «2.3 Alcance», «CAPÍTULO II», «Artículo 5».
_PLAIN_HEADING = re.compile(
    r"^(?:\d+(?:\.\d+){0,3}\.?\s+\S|(?:cap[ií]tulo|art[ií]culo|secci[oó]n|anexo|t[ií]tulo)\b)",
    re.IGNORECASE,
)
# «5 días hábiles antes» o «artículo 47 de la ley»: un renglón que sigue la frase de arriba.
_CONTINUES = re.compile(r"^(?:[\d.]+\s+)?[a-záéíóúñü]")
_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+(?=[\"«¿¡(]?[A-ZÁÉÍÓÚÑ0-9])")
_PARAGRAPH_END = (".", ":", ";", "!", "?", "…")


class TokenCounter(Protocol):
    def count(self, text: str) -> int: ...

    def windows(self, text: str, size: int) -> list[str]:
        """Parte un texto en tramos de hasta `size` tokens, sin perder caracteres."""


@dataclass(frozen=True, slots=True)
class ChunkingProfile:
    strategy: str
    max_tokens: int
    overlap_tokens: int
    tokenizer: str

    def __post_init__(self) -> None:
        if not 0 <= self.overlap_tokens < self.max_tokens:
            raise ValueError((self.overlap_tokens, self.max_tokens))


class Kind(StrEnum):
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    TABLE = "table"


@dataclass(frozen=True, slots=True)
class Block:
    kind: Kind
    text: str
    page: int
    level: int = 0


@dataclass(frozen=True, slots=True)
class Unit:
    """Pieza que nunca se parte más: oración, párrafo corto o grupo de filas de una tabla."""

    text: str
    page: int
    section: tuple[str, ...]
    tokens: int
    joins_previous: bool = False
    is_table: bool = False


@dataclass(frozen=True, slots=True)
class Chunk:
    index: int
    content: str
    heading_path: tuple[str, ...]
    token_count: int
    # Texto del fragmento en cada página que toca, para ubicarlo después.
    parts: tuple[tuple[int, str], ...] = field(default=())


@dataclass(frozen=True, slots=True)
class Region:
    page: int
    x0: float
    y0: float
    x1: float
    y1: float


# ---- De páginas a bloques -------------------------------------------------------------------


def blocks_from(pages: list[CleanPage]) -> list[Block]:
    blocks: list[Block] = []
    for page in pages:
        if page.method == ExtractionMethod.MARKDOWN:
            blocks += _markdown_blocks(page)
        else:
            blocks += _plain_blocks(page)
    return blocks


def _markdown_blocks(page: CleanPage) -> list[Block]:
    blocks: list[Block] = []
    paragraph: list[str] = []
    table: list[str] = []

    def flush() -> None:
        if paragraph:
            blocks.append(Block(Kind.PARAGRAPH, "\n".join(paragraph), page.number))
            paragraph.clear()
        if table:
            blocks.append(Block(Kind.TABLE, "\n".join(table), page.number))
            table.clear()

    for line in page.text.split("\n"):
        heading = _MD_HEADING.match(line)
        if heading:
            flush()
            blocks.append(Block(Kind.HEADING, heading[2], page.number, len(heading[1])))
        elif _MD_TABLE.match(line):
            if paragraph:
                flush()
            table.append(line.strip())
        elif not line.strip():
            flush()
        else:
            if table:
                flush()
            paragraph.append(line.rstrip())
    flush()
    return blocks


def is_plain_heading(line: str) -> bool:
    text = line.strip()
    return (
        0 < len(text) <= HEADING_MAX_CHARS
        and not text.endswith((".", ",", ";"))
        and _CONTINUES.match(text) is None
        and (_PLAIN_HEADING.match(text) is not None or (text.isupper() and len(text) > 3))
    )


def _plain_blocks(page: CleanPage) -> list[Block]:
    """PDF y Word: las líneas de un párrafo se unen hasta una que cierra con puntuación."""
    blocks: list[Block] = []
    lines: list[str] = []
    table: list[str] = []
    for line in [*page.text.split("\n"), ""]:
        text = line.strip()
        if _MD_TABLE.match(text):
            if lines:
                blocks.append(Block(Kind.PARAGRAPH, " ".join(lines), page.number))
                lines = []
            table.append(text)
            continue
        if table:
            blocks.append(Block(Kind.TABLE, "\n".join(table), page.number))
            table = []
        if not text or is_plain_heading(text):
            if lines:
                blocks.append(Block(Kind.PARAGRAPH, " ".join(lines), page.number))
                lines = []
            if text:
                blocks.append(Block(Kind.HEADING, text, page.number, 1))
            continue
        lines.append(text)
        if page.method == ExtractionMethod.DOCX_TEXT or text.endswith(_PARAGRAPH_END):
            blocks.append(Block(Kind.PARAGRAPH, " ".join(lines), page.number))
            lines = []
    return blocks


# ---- De bloques a unidades ------------------------------------------------------------------


def sentences(text: str) -> list[str]:
    return [piece for piece in _SENTENCE_END.split(text) if piece.strip()]


def units_from(blocks: list[Block], profile: ChunkingProfile, counter: TokenCounter) -> list[Unit]:
    units: list[Unit] = []
    path: list[tuple[int, str]] = []
    limit = profile.max_tokens
    for block in blocks:
        if block.kind is Kind.HEADING:
            path = [(level, title) for level, title in path if level < block.level]
            path.append((block.level, block.text))
            continue
        section = tuple(title for _, title in path)
        if block.kind is Kind.TABLE:
            units += _table_units(block, section, limit, counter)
            continue
        tokens = counter.count(block.text)
        if tokens <= limit:
            units.append(Unit(block.text, block.page, section, tokens))
            continue
        first = True
        for sentence in sentences(block.text):
            for piece in _fit(sentence, limit, counter):
                units.append(
                    Unit(piece, block.page, section, counter.count(piece), joins_previous=not first)
                )
                first = False
    return units


def _fit(text: str, limit: int, counter: TokenCounter) -> list[str]:
    return [text] if counter.count(text) <= limit else counter.windows(text, limit)


def _table_units(
    block: Block, section: tuple[str, ...], limit: int, counter: TokenCounter
) -> list[Unit]:
    whole = counter.count(block.text)
    if whole <= limit:
        return [Unit(block.text, block.page, section, whole, is_table=True)]
    rows = block.text.split("\n")
    header = rows[:2] if len(rows) > 1 and _MD_TABLE_RULE.match(rows[1]) else rows[:1]
    body = rows[len(header) :]
    units: list[Unit] = []
    group: list[str] = []
    for row in body:
        candidate = "\n".join([*header, *group, row])
        if group and counter.count(candidate) > limit:
            units += _table_part(header, group, block.page, section, limit, counter)
            group = []
        group.append(row)
    if group:
        units += _table_part(header, group, block.page, section, limit, counter)
    return units


def _table_part(
    header: list[str],
    rows: list[str],
    page: int,
    section: tuple[str, ...],
    limit: int,
    counter: TokenCounter,
) -> list[Unit]:
    """Encabezado más filas. Una sola fila enorme se corta por tokens: es el único caso."""
    text = "\n".join([*header, *rows])
    return [
        Unit(piece, page, section, counter.count(piece), is_table=True)
        for piece in _fit(text, limit, counter)
    ]


# ---- De unidades a fragmentos ---------------------------------------------------------------


def _join(units: list[Unit]) -> str:
    text = ""
    for unit in units:
        separator = " " if unit.joins_previous and not unit.is_table else "\n\n"
        text = unit.text if not text else f"{text}{separator}{unit.text}"
    return text


def _overlap(previous: list[Unit], budget: int) -> list[Unit]:
    taken: list[Unit] = []
    used = 0
    for unit in reversed(previous):
        if unit.is_table or used + unit.tokens > budget:
            break
        taken.insert(0, unit)
        used += unit.tokens
    return taken


def pack(units: list[Unit], profile: ChunkingProfile, counter: TokenCounter) -> list[Chunk]:
    chunks: list[Chunk] = []
    current: list[Unit] = []
    fresh = 0  # unidades nuevas en `current` (no las de solapamiento)

    def close() -> None:
        content = _join(current)
        parts: dict[int, list[str]] = {}
        for unit in current:
            parts.setdefault(unit.page, []).append(unit.text)
        chunks.append(
            Chunk(
                index=len(chunks),
                content=content,
                heading_path=current[0].section,
                token_count=counter.count(content),
                parts=tuple((page, "\n".join(texts)) for page, texts in parts.items()),
            )
        )

    for unit in units:
        if current and unit.section != current[0].section:
            close()
            current, fresh = [], 0
        candidate = [*current, unit]
        if current and counter.count(_join(candidate)) > profile.max_tokens:
            if fresh:
                close()
                carried = _overlap(current, profile.overlap_tokens)
            else:
                carried = []
            current, fresh = carried, 0
            while current and counter.count(_join([*current, unit])) > profile.max_tokens:
                current = current[1:]
        current = [*current, unit]
        fresh += 1
    if current and fresh:
        close()
    return chunks


def split(pages: list[CleanPage], profile: ChunkingProfile, counter: TokenCounter) -> list[Chunk]:
    return pack(units_from(blocks_from(pages), profile, counter), profile, counter)


# ---- Ubicar cada fragmento en sus páginas ---------------------------------------------------

_NOT_LETTERS = re.compile(r"[\W_]+", re.UNICODE)
MIN_BOX_CHARS = 4


def _squash(text: str) -> str:
    return _NOT_LETTERS.sub("", text.casefold())


def locate(chunk: Chunk, boxes: Callable[[int], tuple[TextBox, ...]]) -> list[Region]:
    """Una región por página: el rectángulo que cubre las cajas cuyo texto está en el fragmento.

    Se compara sin espacios ni signos, porque la limpieza unió palabras cortadas por guion.
    """
    regions: list[Region] = []
    for page, text in chunk.parts:
        haystack = _squash(text)
        hits = [
            box
            for box in boxes(page)
            if len(needle := _squash(box.text)) >= MIN_BOX_CHARS and needle in haystack
        ]
        if hits:
            regions.append(
                Region(
                    page,
                    min(b.x0 for b in hits),
                    min(b.y0 for b in hits),
                    max(b.x1 for b in hits),
                    max(b.y1 for b in hits),
                )
            )
    return regions
