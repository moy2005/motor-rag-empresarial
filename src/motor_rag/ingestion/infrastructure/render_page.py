"""Dibuja una página de un PDF como PNG, en un proceso aparte (ADR 0022).

Un PDF no es de confianza: el proceso se corta si tarda y, si pdfium falla, solo cae él.
Además pdfium no admite varios hilos a la vez, y cada dibujo tiene así su propia copia.
No importa Django ni otros módulos: corre también en el extractor aislado.

Uso interno: python -m motor_rag.ingestion.infrastructure.render_page <archivo.pdf> <página>
"""

import os
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

import pypdfium2

# El doble del ancho del visor: nítido en pantallas densas sin pesar de más.
WIDTH = 1200
MAX_HEIGHT = 2400
TIMEOUT_SECONDS = 20
_PNG = b"\x89PNG\r\n\x1a\n"


class RenderError(Exception):
    """Esa página no se pudo dibujar: no existe, está dañada o tardó demasiado."""


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png(pixels: bytes, width: int, height: int, stride: int) -> bytes:
    """PNG RGB sin librerías extra; cada fila va sin filtro."""
    row = width * 3
    rows = b"".join(b"\x00" + pixels[y * stride : y * stride + row] for y in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        _PNG
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(rows, 6))
        + _chunk(b"IEND", b"")
    )


def draw(path: Path, number: int) -> bytes:
    pdf = pypdfium2.PdfDocument(path)
    try:
        page = pdf[number - 1]
        width, height = page.get_size()
        scale = min(WIDTH / max(width, 1), MAX_HEIGHT / max(height, 1))
        bitmap = page.render(scale=scale, rev_byteorder=True)
        return png(bytes(bitmap.buffer), bitmap.width, bitmap.height, bitmap.stride)
    finally:
        pdf.close()


def render_page(data: bytes, number: int) -> bytes:
    """La página `number`, desde 1, dibujada en otro proceso."""
    with tempfile.TemporaryDirectory(prefix="pagina-") as folder:
        path = Path(folder) / "documento.pdf"
        path.write_bytes(data)
        # Sin las variables de la aplicación: el proceso no necesita ningún secreto.
        env = {
            key: os.environ[key]
            for key in ("PATH", "PYTHONPATH", "SYSTEMROOT", "HOME")
            if key in os.environ
        }
        try:
            result = subprocess.run(  # noqa: S603 (comando fijo, sin shell)
                [sys.executable, "-m", __name__, str(path), str(number)],
                check=False,
                capture_output=True,
                timeout=TIMEOUT_SECONDS,
                env=env,
            )
        except subprocess.TimeoutExpired as error:
            raise RenderError from error
    if result.returncode != 0 or not result.stdout.startswith(_PNG):
        raise RenderError
    return result.stdout


if __name__ == "__main__":
    sys.stdout.buffer.write(draw(Path(sys.argv[1]), int(sys.argv[2])))
