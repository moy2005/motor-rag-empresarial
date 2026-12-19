"""Tablas de un PDF: se reconocen por la posición de sus textos y se escriben por filas (ADR 0024).

Un PDF no dice que algo es una tabla: solo trae textos con su lugar, en el orden en que se
dibujaron. Aquí se juntan en celdas y filas, y las filas con columnas alineadas se escriben
como una tabla de Markdown, que es lo que ya entienden la fragmentación y el chat.

Ante la duda la página queda como estaba: un párrafo convertido en tabla es peor que una tabla
sin reconocer.
"""

import re
from dataclasses import dataclass, replace
from itertools import pairwise

from motor_rag.ingestion.domain.cleaning import HYPHENATED
from motor_rag.ingestion.domain.highlight import letters_of
from motor_rag.ingestion.domain.pages import ExtractedPage, ExtractionMethod, TextBox

# Con OCR cada renglón llega como una sola caja: no hay columnas que reconocer.
_WITH_LAYOUT = {ExtractionMethod.PDF_TEXT, ExtractionMethod.DOCX_PDF}

# Todas las distancias son múltiplos de la altura de la letra.
SAME_TEXT = 0.5  # más separados que esto en el renglón, son dos celdas
WORD_SPACE = 0.15  # más juntos que esto, son pedazos de una palabra
WRAPPED_LINE = 1.0  # separación máxima entre dos renglones de la misma celda
ROW_GAP = 4.0  # más abajo que esto ya no es la misma tabla
# Una fila sin primera celda es la continuación de la de arriba si está así de pegada,
# comparada con la separación normal entre filas.
TIGHTER = 0.75
PROSE_CHARS = 25

_CURRENCY = re.compile(r"^(?:US|MX|MXN|USD)?\s?[$€£]$")
# «•», «a)», «3.», «1.2»: el inicio de una lista o de un título, no una celda.
_MARKER = re.compile(r"^(?:[^\w\s]+|o|\(?\w{1,3}[.)]|\d+(?:\.\d+)+\.?)$")
_LEADERS = re.compile(r"\.{4,}|(?:\. ){4,}|…{2,}")
# Una cantidad que no cupo en la celda: «$150,000.0» y abajo «0».
_CUT_NUMBER = re.compile(r"(\d[.,]\d{0,2})\n(?=\d{1,3}$)", re.MULTILINE)


@dataclass(slots=True)
class _Cell:
    """Uno o más renglones de texto, uno debajo de otro. Coordenadas en puntos, desde arriba."""

    boxes: list[int]
    lines: list[str]
    x0: float
    y0: float
    x1: float
    y1: float
    height: float  # de la letra
    last_y0: float  # del último renglón
    last_x1: float

    @property
    def text(self) -> str:
        joined = HYPHENATED.sub(r"\1", "\n".join(self.lines))
        joined = _CUT_NUMBER.sub(r"\1", joined)
        return " ".join(joined.split())

    def below(self, other: "_Cell") -> None:
        self.boxes += other.boxes
        self.lines += other.lines
        self.x0, self.x1 = min(self.x0, other.x0), max(self.x1, other.x1)
        self.y1 = max(self.y1, other.y1)
        self.height = max(self.height, other.height)
        self.last_y0, self.last_x1 = other.last_y0, other.last_x1


@dataclass(slots=True)
class _Row:
    cells: list[_Cell]

    @property
    def y0(self) -> float:
        return min(cell.y0 for cell in self.cells)

    @property
    def y1(self) -> float:
        return max(cell.y1 for cell in self.cells)

    @property
    def height(self) -> float:
        return max(cell.height for cell in self.cells)

    @property
    def boxes(self) -> list[int]:
        return [index for cell in self.cells for index in cell.boxes]


@dataclass(slots=True)
class _Table:
    rows: list[list[_Cell | None]]
    group: _Row | None = None  # encabezado de encabezados: «Nacional» sobre «Mínimo» y «Máximo»

    @property
    def boxes(self) -> list[int]:
        above = self.group.boxes if self.group else []
        return above + [index for row in self.rows for cell in row if cell for index in cell.boxes]

    def markdown(self) -> str:
        texts = [[cell.text if cell else "" for cell in row] for row in self.rows]
        if self.group:
            texts[0] = self._grouped(self.group.cells, texts[0])
        return as_markdown(texts)

    def _grouped(self, above: list[_Cell], header: list[str]) -> list[str]:
        """«Nacional Mínimo», «Nacional Máximo»: cada columna con su grupo. Un encabezado que no
        tiene nada debajo («Puesto») es de una sola columna."""
        columns = _columns(self.rows)
        single = {
            id(cell)
            for (x0, x1), text in zip(columns, header, strict=True)
            if not text
            for cell in above
            if cell.x0 < x1 and cell.x1 > x0
        }
        groups = [cell for cell in above if id(cell) not in single]
        texts = []
        for (x0, x1), text in zip(columns, header, strict=True):
            if text:
                started = [cell for cell in groups if cell.x0 <= x1]
                owner = started[-1] if started else groups[0] if groups else None
            else:
                owner = next(
                    (c for c in above if id(c) in single and c.x0 < x1 and c.x1 > x0), None
                )
            texts.append(f"{owner.text} {text}".strip() if owner else text)
        return texts


def as_markdown(rows: list[list[str]]) -> str:
    """La primera fila es el encabezado. Una barra dentro de una celda agregaría columnas."""
    lines = ["| " + " | ".join(cell.replace("|", "/") for cell in row) + " |" for row in rows]
    lines.insert(1, "|" + " --- |" * len(rows[0]))
    return "\n".join(lines)


def with_tables(page: ExtractedPage) -> ExtractedPage:
    """La página con sus tablas por filas, en el texto y en el orden de las cajas."""
    if page.method not in _WITH_LAYOUT or not page.width or not page.height:
        return page
    tables = _tables(_rows(_lines(page.boxes, page.width, page.height)))
    if not tables:
        return page
    places = _places(page)
    text = page.text
    boxes = list(page.boxes)
    for table in reversed(tables):
        used = table.boxes
        first, last = min(used), max(used)
        limits = _limits(page, places, first, last)
        if limits is None:
            continue
        start, end = limits
        text = f"{text[:start]}{table.markdown()}{text[end:]}"
        # Celda por celda, así una frase que ocupa dos renglones de una celda queda seguida.
        boxes[first : last + 1] = [page.boxes[index] for index in used]
    return replace(page, text=text, boxes=tuple(boxes))


# ---- De cajas a renglones, celdas y filas ---------------------------------------------------


def _same_line(a: _Cell, b: _Cell) -> bool:
    shared = min(a.y1, b.y1) - max(a.last_y0, b.last_y0)
    return shared >= 0.5 * min(a.y1 - a.last_y0, b.y1 - b.last_y0)


def _lines(boxes: tuple[TextBox, ...], width: float, height: float) -> list[_Cell]:
    """Une las cajas seguidas de un renglón que se tocan: una palabra en negritas es otra caja."""
    found: list[_Cell] = []
    for index, box in enumerate(boxes):
        size = (box.y1 - box.y0) * height
        line = _Cell(
            [index],
            [" ".join(box.text.split())],
            box.x0 * width,
            box.y0 * height,
            box.x1 * width,
            box.y1 * height,
            size,
            box.y0 * height,
            box.x1 * width,
        )
        last = found[-1] if found else None
        if last is not None and _same_line(last, line):
            gap = line.x0 - last.x1
            em = max(last.height, size)
            # En formato de contabilidad el signo de pesos queda lejos de su cantidad.
            currency = _CURRENCY.match(last.lines[0]) is not None and gap > 0
            if -SAME_TEXT * em <= gap <= SAME_TEXT * em or currency:
                space = " " if gap > WORD_SPACE * em else ""
                last.lines[0] += space + line.lines[0]
                last.boxes.append(index)
                last.x1 = last.last_x1 = max(last.x1, line.x1)
                last.y0 = last.last_y0 = min(last.y0, line.y0)
                last.y1 = max(last.y1, line.y1)
                last.height = em
                continue
        found.append(line)
    return found


def _continues(row: _Row, line: _Cell) -> bool:
    """¿Es el siguiente renglón de la última celda?"""
    cell = row.cells[-1]
    if len(row.cells) > 1 and line.x0 <= row.cells[-2].x1:
        return False  # empieza a la izquierda de su celda: es texto nuevo
    gap = line.y0 - cell.y1
    size = max(cell.height, line.height)
    below = line.y0 > cell.last_y0 and gap <= WRAPPED_LINE * size
    return below and line.x0 < cell.x1 and line.x1 > cell.x0


def _beside(rows: list[_Row], line: _Cell) -> bool:
    """¿Es la celda siguiente de la última fila? Puede empezar más arriba si está centrada."""
    row = rows[-1]
    if line.x0 <= row.cells[-1].last_x1:
        return False
    size = max(row.height, line.height)
    top = row.y0 - ROW_GAP * size
    if len(rows) > 1 and rows[-2].y1 <= row.y0:
        top = max(top, rows[-2].y1 - 0.3 * size)
    return top <= line.y0 < row.y1 - 0.3 * line.height


def _has_text_above(row: _Row, line: _Cell) -> bool:
    """El párrafo o título que está encima de la primera celda no es parte de ella: se separa si
    la celda siguiente empieza a la altura del último renglón o si la invade."""
    cell = row.cells[0]
    if len(row.cells) > 1 or len(cell.lines) == 1:
        return False
    return line.y0 >= cell.last_y0 - 0.3 * line.height or line.x0 <= cell.x1


def _rows(lines: list[_Cell]) -> list[_Row]:
    rows: list[_Row] = []
    # Renglones de la primera celda de la última fila, por si hay que separarlos.
    first: list[_Cell] = []
    for line in lines:
        if rows and _beside(rows, line):
            if _has_text_above(rows[-1], line):
                rows[-1] = _Row([_merged(first[:-1])])
                rows.append(_Row([_merged(first[-1:])]))
            rows[-1].cells.append(line)
        elif rows and _continues(rows[-1], line):
            if len(rows[-1].cells) == 1:
                first.append(_merged([line]))
            rows[-1].cells[-1].below(line)
        else:
            first = [_merged([line])]
            rows.append(_Row([line]))
    return rows


def _merged(lines: list[_Cell]) -> _Cell:
    head = lines[0]
    cell = replace(head, boxes=list(head.boxes), lines=list(head.lines))
    for line in lines[1:]:
        cell.below(line)
    return cell


# ---- De filas a tablas ----------------------------------------------------------------------


def _tables(rows: list[_Row]) -> list[_Table]:
    tables: list[_Table] = []
    start = used = 0
    while start < len(rows):
        size = _run(rows[start:])
        table = _build(rows[start : start + size]) if size > 1 else None
        if table is not None:
            _add_header(table, rows[used:start])
            tables.append(table)
            used = start + size
        start += max(1, size)
    return tables


def _add_header(table: _Table, above: list[_Row]) -> None:
    """Un encabezado con menos celdas que las filas: con la esquina vacía o en dos pisos."""
    columns = _columns(table.rows)
    top = _extent(table.rows[0])[0]
    if not above or not _is_header(above[-1], columns, top):
        return
    row = above[-1]
    table.rows.insert(0, _placed(row, columns))
    if len(above) > 1 and _is_header(above[-2], columns, row.y0, spanning=True):
        table.group = above[-2]


def _is_header(
    row: _Row, columns: list[tuple[float, float]], below: float, *, spanning: bool = False
) -> bool:
    near = row.y0 < below and below - row.y1 <= ROW_GAP / 2 * row.height
    fewer = 2 <= len(row.cells) < len(columns)
    return near and fewer and (spanning or _assign(row, columns) is not None)


def _run(rows: list[_Row]) -> int:
    """Cuántas filas seguidas comparten las columnas de la primera."""
    columns = [(cell.x0, cell.x1) for cell in rows[0].cells]
    if len(columns) < 2:
        return 0
    size = last = 1
    widest = 0.0  # la mayor separación entre filas hasta ahora
    for before, row in pairwise(rows):
        gap = row.y0 - before.y1
        if row.y0 <= before.y0 or gap > ROW_GAP * max(before.height, row.height):
            break
        if _starts_another(before, row, columns, gap, widest):
            break
        widest = max(widest, gap)
        if len(row.cells) == len(columns):
            wider = [
                (min(x0, cell.x0), max(x1, cell.x1))
                for (x0, x1), cell in zip(columns, row.cells, strict=True)
            ]
            if any(a[1] >= b[0] for a, b in pairwise(wider)):
                break
            columns = wider
        elif _assign(row, columns) is None:
            break
        size += 1
        # Un título o párrafo corto debajo de la tabla no es su última fila.
        if len(row.cells) > 1 or _hangs(before, row, columns):
            last = size
    return last


def _starts_another(
    before: _Row, row: _Row, columns: list[tuple[float, float]], gap: float, widest: float
) -> bool:
    """Un texto solo en la primera columna puede ser un subtítulo («Viajes nacionales») o el
    título de otra tabla: es de otra si está más separado o si lo que sigue no llena las
    mismas columnas."""

    def alone(candidate: _Row) -> bool:
        return len(candidate.cells) == 1 and candidate.cells[0].x0 <= columns[0][1]

    if alone(row):
        return widest > 0 and gap > 1.5 * widest
    return alone(before) and len(row.cells) != len(columns)


def _hangs(before: _Row, row: _Row, columns: list[tuple[float, float]]) -> bool:
    """Un solo texto que no está en la primera columna: el resto de una celda de arriba."""
    tight = row.y0 - before.y1 <= WRAPPED_LINE * row.height
    return tight and row.cells[0].x0 > columns[0][1]


def _assign(row: _Row, columns: list[tuple[float, float]]) -> list[int] | None:
    """A qué columna va cada celda de una fila incompleta; None si no acomodan."""
    taken: list[int] = []
    for cell in row.cells:
        over = [i for i, (x0, x1) in enumerate(columns) if cell.x0 < x1 and cell.x1 > x0]
        if len(over) > 1:
            return None
        middle = (cell.x0 + cell.x1) / 2
        column = (
            over[0]
            if over
            else min(range(len(columns)), key=lambda i: abs(sum(columns[i]) / 2 - middle))
        )
        if taken and column <= taken[-1]:
            return None
        taken.append(column)
    return taken


def _build(rows: list[_Row]) -> _Table | None:
    full = [list[_Cell | None](row.cells) for row in rows if len(row.cells) == len(rows[0].cells)]
    columns = _columns(full)
    grid = _join_wrapped([_placed(row, columns) for row in rows])
    return _Table(grid) if len(grid) > 1 and _looks_like_table(grid) else None


def _columns(grid: list[list[_Cell | None]]) -> list[tuple[float, float]]:
    """De dónde a dónde llega el texto de cada columna."""
    columns = []
    for column in zip(*grid, strict=True):
        cells = [cell for cell in column if cell]
        columns.append((min(cell.x0 for cell in cells), max(cell.x1 for cell in cells)))
    return columns


def _placed(row: _Row, columns: list[tuple[float, float]]) -> list[_Cell | None]:
    cells: list[_Cell | None] = [None] * len(columns)
    order = range(len(columns)) if len(row.cells) == len(columns) else _assign(row, columns) or []
    for column, cell in zip(order, row.cells, strict=True):
        cells[column] = cell
    return cells


def _extent(row: list[_Cell | None]) -> tuple[float, float]:
    cells = [cell for cell in row if cell]
    return min(cell.y0 for cell in cells), max(cell.y1 for cell in cells)


def _join_wrapped(grid: list[list[_Cell | None]]) -> list[list[_Cell | None]]:
    """Algunos programas escriben renglón por renglón y no celda por celda: el segundo renglón
    de las celdas llega como una fila sin primera celda y más pegada que las demás."""
    extents = [_extent(row) for row in grid]
    gaps = [b[0] - a[1] for a, b in pairwise(extents)]
    normal = [gap for gap, row in zip(gaps, grid[1:], strict=True) if row[0]]
    if not normal:
        return grid
    joined = [grid[0]]
    for gap, row in zip(gaps, grid[1:], strict=True):
        above = joined[-1]
        fits = all(above[i] is not None for i, cell in enumerate(row) if cell)
        if row[0] is None and fits and gap < TIGHTER * min(normal):
            for upper, cell in zip(above, row, strict=True):
                if upper and cell:
                    upper.below(cell)
        else:
            joined.append(row)
    return joined


def _looks_like_table(grid: list[list[_Cell | None]]) -> bool:
    texts = [[cell.text if cell else "" for cell in row] for row in grid]
    if sum(1 for row in texts if sum(map(bool, row)) > 1) < 2:
        return False
    if any(_LEADERS.search(text) for row in texts for text in row):
        return False  # un índice: «Objetivo ........ 3»
    if len(texts[0]) == 2 and all(_MARKER.match(row[0]) for row in texts if row[0]):
        return False  # una lista
    # Dos columnas de texto corrido: renglones largos que siguen la frase de arriba.
    below = [row[0] for row in texts[1:] if row[0]]
    running = sum(1 for text in below if text[0].islower())
    long = sum(len(text) for text in below) > PROSE_CHARS * len(below)
    return not (below and long and running * 2 >= len(below))


# ---- Ubicar la tabla en el texto de la página -----------------------------------------------


def _places(page: ExtractedPage) -> list[tuple[int, int] | None]:
    """Dónde está cada caja dentro del texto; None si no tiene letras o no coincide."""
    haystack, positions = letters_of(page.text)
    cursor = 0
    places: list[tuple[int, int] | None] = []
    for box in page.boxes:
        needle, _ = letters_of(box.text)
        # Va justo después de la anterior; el margen cubre algo que no quedó en ninguna caja.
        at = haystack.find(needle, cursor, cursor + len(needle) + 40) if needle else -1
        if at < 0:
            places.append(None)
            continue
        cursor = at + len(needle)
        places.append((positions[at], positions[cursor - 1] + 1))
    return places


def _limits(
    page: ExtractedPage, places: list[tuple[int, int] | None], first: int, last: int
) -> tuple[int, int] | None:
    """Los renglones completos que ocupan esas cajas, sin tocar el texto de las vecinas. None si
    falta ubicar alguna: se repetiría o se perdería texto."""
    text = page.text
    if any(
        place is None and letters_of(box.text)[0]
        for place, box in zip(places[first : last + 1], page.boxes[first : last + 1], strict=True)
    ):
        return None
    inside = [place for place in places[first : last + 1] if place]
    if not inside:
        return None
    previous = max((place[1] for place in places[:first] if place), default=0)
    following = min((place[0] for place in places[last + 1 :] if place), default=len(text))
    start = max(previous, text.rfind("\n", 0, inside[0][0]) + 1)
    stop = text.find("\n", inside[-1][1])
    end = min(following, stop if stop >= 0 else len(text))
    return start, end
