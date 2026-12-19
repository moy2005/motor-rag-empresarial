"""PDF con texto real, fabricados a mano para las pruebas: nada viene de documentos reales."""

import zlib

import pypdfium2


def _escape(line: str) -> bytes:
    return line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1")


def text_pdf(pages: list[list[str]]) -> bytes:
    """Un PDF carta con Helvetica 12; cada lista es una página y cada texto, una línea."""
    count = len(pages)
    # 1 catálogo, 2 árbol de páginas, 3 fuente; luego por página: hoja y contenido.
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(count))
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {count} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    for index, lines in enumerate(pages):
        content = (
            b"BT /F1 12 Tf 72 720 Td 16 TL "
            + b" ".join(b"(" + _escape(line) + b") Tj T*" for line in lines)
            + b" ET"
        )
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * index} 0 R >>".encode()
        )
        objects.append(
            f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream"
        )
    return _assemble(objects)


def table_pdf(rows: list[list[str]], width: int = 150) -> bytes:
    """Una página con una tabla: cada celda es un texto aparte, como la escribe Word."""
    cells = b" ".join(
        f"BT /F1 12 Tf {72 + column * width} {700 - row * 20} Td (".encode()
        + _escape(cell)
        + b") Tj ET"
        for row, values in enumerate(rows)
        for column, cell in enumerate(values)
    )
    return _assemble(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [4 0 R] /Count 1 >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 3 0 R >> >> /Contents 5 0 R >>",
            f"<< /Length {len(cells)} >>\nstream\n".encode() + cells + b"\nendstream",
        ]
    )


def _assemble(objects: list[bytes]) -> bytes:
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    size = len(objects) + 1
    out += f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def scanned_pdf(lines: list[str], dpi: int = 200) -> bytes:
    """Una página que solo es una imagen del texto, como un escaneo: no tiene capa de texto."""
    source = pypdfium2.PdfDocument(text_pdf([lines]))
    try:
        page = source[0]
        bitmap = page.render(scale=dpi / 72, grayscale=True)
        width, height, stride = bitmap.width, bitmap.height, bitmap.stride
        raw = bytes(bitmap.buffer)
        bitmap.close()
        page.close()
    finally:
        source.close()
    pixels = zlib.compress(b"".join(raw[y * stride : y * stride + width] for y in range(height)))
    content = b"q 612 0 0 792 0 0 cm /Im1 Do Q"
    return _assemble(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /XObject << /Im1 5 0 R >> >> /Contents 4 0 R >>",
            f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream",
            (
                f"<< /Type /XObject /Subtype /Image /Width {width} /Height {height} "
                f"/ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode "
                f"/Length {len(pixels)} >>\nstream\n"
            ).encode()
            + pixels
            + b"\nendstream",
        ]
    )
