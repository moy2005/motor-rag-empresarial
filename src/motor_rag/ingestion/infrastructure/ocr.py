"""OCR con Tesseract en español para páginas sin texto (escaneos). La página se dibuja en gris
con pdfium y Tesseract devuelve cada palabra con su posición; se agrupan por línea."""

import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import pypdfium2

from motor_rag.ingestion.domain.jobs import ErrorCode, IngestionError
from motor_rag.ingestion.domain.pages import ExtractedPage, ExtractionMethod, TextBox, clean_text

DPI = 300
# Una página gigante se dibuja más chica: más de esto no mejora el OCR y gasta memoria.
MAX_PIXELS_SIDE = 6000
TIMEOUT_SECONDS = 120
MIN_CONFIDENCE = 30


@dataclass(slots=True)
class _Line:
    words: list[str] = field(default_factory=list)
    left: int = 10**9
    top: int = 10**9
    right: int = 0
    bottom: int = 0


def lines_from_tsv(tsv: str, width: int, height: int) -> tuple[str, tuple[TextBox, ...]]:
    """Texto por líneas (párrafos separados por una línea en blanco) y una caja por línea."""
    lines: dict[tuple[str, str, str], _Line] = {}
    for row in tsv.splitlines()[1:]:
        cells = row.split("\t")
        if len(cells) < 12 or cells[0] != "5":
            continue
        word = cells[11].strip()
        try:
            confidence = float(cells[10])
            left, top, w, h = (int(v) for v in cells[6:10])
        except ValueError:
            continue
        if not word or confidence < MIN_CONFIDENCE:
            continue
        line = lines.setdefault((cells[2], cells[3], cells[4]), _Line())
        line.words.append(word)
        line.left, line.top = min(line.left, left), min(line.top, top)
        line.right, line.bottom = max(line.right, left + w), max(line.bottom, top + h)
    text: list[str] = []
    boxes: list[TextBox] = []
    paragraph: tuple[str, str] | None = None
    for (block, par, _), line in lines.items():
        if paragraph is not None and paragraph != (block, par):
            text.append("")
        paragraph = (block, par)
        content = " ".join(line.words)
        text.append(content)
        boxes.append(
            TextBox(
                content,
                round(min(1.0, line.left / width), 5),
                round(min(1.0, line.top / height), 5),
                round(min(1.0, line.right / width), 5),
                round(min(1.0, line.bottom / height), 5),
            )
        )
    return clean_text("\n".join(text)), tuple(boxes)


def pgm(buffer: bytes, width: int, height: int, stride: int) -> bytes:
    """Imagen en gris sin compresión (PGM), que Tesseract lee sin librerías extra."""
    rows = b"".join(buffer[y * stride : y * stride + width] for y in range(height))
    return f"P5 {width} {height} 255\n".encode() + rows


class TesseractOcr:
    def __init__(self, binary: str, language: str = "spa") -> None:
        self._binary = binary
        self._language = language

    def read(self, pdf: pypdfium2.PdfDocument, index: int) -> ExtractedPage | None:
        """None si Tesseract no encontró texto: la página queda como estaba."""
        page = pdf[index]
        try:
            width, height = page.get_size()
            scale = min(DPI / 72, MAX_PIXELS_SIDE / max(width, height, 1))
            bitmap = page.render(scale=scale, grayscale=True)
            try:
                image = pgm(bytes(bitmap.buffer), bitmap.width, bitmap.height, bitmap.stride)
                pixels = (bitmap.width, bitmap.height)
            finally:
                bitmap.close()
        finally:
            page.close()
        text, boxes = lines_from_tsv(self._tsv(image), *pixels)
        if not text.strip():
            return None
        return ExtractedPage(
            number=index + 1,
            text=text,
            method=ExtractionMethod.OCR,
            width=round(width, 2),
            height=round(height, 2),
            boxes=boxes,
        )

    def _tsv(self, image: bytes) -> str:
        with tempfile.TemporaryDirectory(prefix="ocr-") as folder:
            path = Path(folder) / "pagina.pgm"
            path.write_bytes(image)
            try:
                result = subprocess.run(  # noqa: S603 (comando fijo, sin shell)
                    [self._binary, str(path), "stdout", "-l", self._language, "tsv"],
                    check=False,
                    capture_output=True,
                    timeout=TIMEOUT_SECONDS,
                    env={"OMP_THREAD_LIMIT": "1"},
                )
            except subprocess.TimeoutExpired as error:
                raise IngestionError(ErrorCode.EXTRACTION_TIMEOUT) from error
        return result.stdout.decode("utf-8", errors="replace") if result.returncode == 0 else ""
