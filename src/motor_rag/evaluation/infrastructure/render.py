"""Fabrica los archivos del corpus a partir de su fuente: PDF con texto, PDF escaneado, Word y
Markdown. Todo determinista: el mismo texto da siempre los mismos bytes.

Los PDF llevan encabezado y pie que se repiten, como los reales, para que la limpieza trabaje.
Si una página no cabe, falla: así la página esperada de cada pregunta es la que se escribió.
"""

import io
import textwrap
import zipfile
import zlib
from xml.sax.saxutils import escape

import pypdfium2

from motor_rag.evaluation.domain.corpus import Block, CorpusError, Format, SourceDocument

WIDTH, HEIGHT = 612, 792
LEFT, RIGHT = 72, 540
TOP, BOTTOM = 735, 60
GUTTER = 24
# Caracteres por línea con Helvetica a 11 pt en todo el ancho; se reparte por columna o celda.
CHARS_FULL = 82
STYLES = {  # tipo: (fuente, tamaño, interlineado, espacio después, caracteres a todo lo ancho)
    "h1": ("F2", 16, 20, 8, 50),
    "h2": ("F2", 13, 17, 5, 62),
    "p": ("F1", 11, 14, 6, CHARS_FULL),
    "li": ("F1", 11, 14, 3, CHARS_FULL - 4),
}
TABLE_SIZE, TABLE_LEADING = 10, 13
SCAN_DPI = 150


def _text(value: str, code: str) -> bytes:
    try:
        raw = value.encode("cp1252")
    except UnicodeEncodeError as error:
        raise CorpusError(f"{code}: carácter que el PDF no puede escribir en «{value}»") from error
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


class _Page:
    def __init__(self, code: str, number: int) -> None:
        self.code, self.number = code, number
        self.ops: list[bytes] = []

    def write(self, font: str, size: int, x: float, y: float, text: str) -> None:
        self.ops.append(
            f"BT /{font} {size} Tf {x:.1f} {y:.1f} Td (".encode()
            + _text(text, self.code)
            + b") Tj ET"
        )


def _block(page: _Page, block: Block, x: float, y: float, width: float) -> float:
    """Escribe un bloque desde `y` hacia abajo; devuelve dónde queda la siguiente línea."""
    share = width / (RIGHT - LEFT)
    if block.kind == "table":
        columns = max(len(row) for row in block.rows)
        cell = width / columns
        chars = max(8, int(cell / (TABLE_SIZE * 0.5)) - 2)
        for index, row in enumerate(block.rows):
            wrapped = [textwrap.wrap(text, chars, break_long_words=False) or [""] for text in row]
            for col, lines in enumerate(wrapped):
                for line_no, line in enumerate(lines):
                    font = "F2" if index == 0 else "F1"
                    page.write(font, TABLE_SIZE, x + col * cell, y - line_no * TABLE_LEADING, line)
            y -= max(len(lines) for lines in wrapped) * TABLE_LEADING + 3
        return y - 6
    font, size, leading, after, chars = STYLES[block.kind]
    indent = 12 if block.kind == "li" else 0
    text = f"- {block.text}" if block.kind == "li" else block.text
    for line_no, line in enumerate(
        textwrap.wrap(text, int(chars * share), break_long_words=False, break_on_hyphens=False)
    ):
        page.write(font, size, x + (indent if line_no else 0), y, line)
        y -= leading
    return y - after


def _layout(doc: SourceDocument) -> list[_Page]:
    pages = []
    for number, source in enumerate(doc.pages, start=1):
        page = _Page(doc.code, number)
        columns = 2 if source.columns else 1
        width = (RIGHT - LEFT - GUTTER * (columns - 1)) / columns
        column, y = 0, float(TOP)
        # A dos columnas, el texto se reparte a la mitad, como en un folleto.
        half = sum(_height(block, width) for block in source.blocks) / 2
        for block in source.blocks:
            if (
                column == 0
                and columns == 2
                and (TOP - y >= half or y - _height(block, width) < BOTTOM)
            ):
                column, y = 1, TOP
            y = _block(page, block, LEFT + column * (width + GUTTER), y, width)
            if y < BOTTOM:
                raise CorpusError(f"{doc.code}: la página {number} no cabe")
        pages.append(page)
    total = len(pages)
    for page in pages:
        page.write("F1", 8, LEFT, 760, f"Arcilla Soluciones - {doc.code} - {doc.title}")
        page.write("F1", 8, LEFT, 36, f"Página {page.number} de {total}")
    return pages


def _height(block: Block, width: float) -> float:
    return TOP - _block(_Page("", 0), block, LEFT, TOP, width)


def _assemble(objects: list[bytes]) -> bytes:
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n".encode()
    out += f"startxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def _stream(header: str, data: bytes) -> bytes:
    return f"<< {header} /Length {len(data)} >>\nstream\n".encode() + data + b"\nendstream"


def text_pdf(doc: SourceDocument) -> bytes:
    pages = _layout(doc)
    # 1 catálogo, 2 árbol, 3 y 4 fuentes; luego por página: hoja y contenido.
    kids = " ".join(f"{5 + 2 * i} 0 R" for i in range(len(pages)))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    ]
    for index, page in enumerate(pages):
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {WIDTH} {HEIGHT}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
            f"/Contents {6 + 2 * index} 0 R >>".encode()
        )
        objects.append(_stream("", b"\n".join(page.ops)))
    return _assemble(objects)


def scanned_pdf(doc: SourceDocument) -> bytes:
    """Cada página es solo una imagen en gris de la versión con texto: no hay capa de texto."""
    source = pypdfium2.PdfDocument(text_pdf(doc))
    images = []
    try:
        for index in range(len(source)):
            page = source[index]
            bitmap = page.render(scale=SCAN_DPI / 72, grayscale=True)
            width, height, stride = bitmap.width, bitmap.height, bitmap.stride
            raw = bytes(bitmap.buffer)
            bitmap.close()
            page.close()
            rows = b"".join(raw[y * stride : y * stride + width] for y in range(height))
            images.append((width, height, zlib.compress(rows, 9)))
    finally:
        source.close()
    kids = " ".join(f"{3 + 3 * i} 0 R" for i in range(len(images)))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(images)} >>".encode(),
    ]
    draw = f"q {WIDTH} 0 0 {HEIGHT} 0 0 cm /Im1 Do Q".encode()
    for index, (width, height, pixels) in enumerate(images):
        first = 3 + 3 * index
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {WIDTH} {HEIGHT}] "
            f"/Resources << /XObject << /Im1 {first + 2} 0 R >> >> "
            f"/Contents {first + 1} 0 R >>".encode()
        )
        objects.append(_stream("", draw))
        objects.append(
            _stream(
                f"/Type /XObject /Subtype /Image /Width {width} /Height {height} "
                "/ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode",
                pixels,
            )
        )
    return _assemble(objects)


_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_TYPES = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" '
    'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" ContentType="application/'
    'vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    "</Types>"
)
_RELS = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
    'relationships/officeDocument" Target="word/document.xml"/>'
    "</Relationships>"
)


def _run(text: str, size: int = 22, bold: bool = False) -> str:
    style = f'<w:rPr>{"<w:b/>" if bold else ""}<w:sz w:val="{size}"/></w:rPr>'
    return f'<w:r>{style}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def _word_block(block: Block) -> str:
    if block.kind == "table":
        rows = "".join(
            "<w:tr>"
            + "".join(f"<w:tc><w:p>{_run(cell, 20, index == 0)}</w:p></w:tc>" for cell in row)
            + "</w:tr>"
            for index, row in enumerate(block.rows)
        )
        return f"<w:tbl>{rows}</w:tbl>"
    size, bold = {"h1": (32, True), "h2": (26, True)}.get(block.kind, (22, False))
    text = f"- {block.text}" if block.kind == "li" else block.text
    return f"<w:p>{_run(text, size, bold)}</w:p>"


def docx(doc: SourceDocument) -> bytes:
    page_break = '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'
    body = page_break.join(
        "".join(_word_block(block) for block in page.blocks) for page in doc.pages
    )
    document = f'<w:document xmlns:w="{_W}"><w:body>{body}</w:body></w:document>'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in (
            ("[Content_Types].xml", _TYPES),
            ("_rels/.rels", _RELS),
            ("word/document.xml", document),
        ):
            # Fecha fija: mismos bytes en cada generación.
            archive.writestr(zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0)), content)
    return buffer.getvalue()


def render(doc: SourceDocument) -> bytes:
    if doc.format is Format.PDF:
        return text_pdf(doc)
    if doc.format is Format.SCANNED:
        return scanned_pdf(doc)
    if doc.format is Format.DOCX:
        return docx(doc)
    return doc.markdown.encode()
