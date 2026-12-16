"""Páginas extraídas: texto y cajas con coordenadas normalizadas de 0 a 1, desde arriba a la
izquierda. Las cajas sirven después para resaltar el pasaje citado (fase 7)."""

from dataclasses import dataclass

# Una página con menos caracteres visibles que esto probablemente es una imagen: pide OCR.
OCR_MIN_CHARS = 20


class ExtractionMethod:
    PDF_TEXT = "pdf-text"
    MARKDOWN = "markdown"
    DOCX_TEXT = "docx-text"


@dataclass(frozen=True, slots=True)
class TextBox:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float

    def __post_init__(self) -> None:
        coords = (self.x0, self.y0, self.x1, self.y1)
        if not all(0.0 <= value <= 1.0 for value in coords):
            raise ValueError(coords)
        if self.x0 > self.x1 or self.y0 > self.y1:
            raise ValueError(coords)


@dataclass(frozen=True, slots=True)
class ExtractedPage:
    number: int
    text: str
    method: str
    width: float | None = None
    height: float | None = None
    boxes: tuple[TextBox, ...] = ()

    @property
    def needs_ocr(self) -> bool:
        return self.method == ExtractionMethod.PDF_TEXT and needs_ocr(self.text)


def needs_ocr(text: str) -> bool:
    return sum(1 for ch in text if not ch.isspace()) < OCR_MIN_CHARS


def _clamp(value: float) -> float:
    return min(1.0, max(0.0, value))


def normalize_box(
    text: str, left: float, bottom: float, right: float, top: float, width: float, height: float
) -> TextBox:
    """De coordenadas PDF (origen abajo a la izquierda, en puntos) a 0-1 desde arriba."""
    x0, x1 = sorted((_clamp(left / width), _clamp(right / width)))
    y0, y1 = sorted((_clamp(1 - top / height), _clamp(1 - bottom / height)))
    return TextBox(text, round(x0, 5), round(y0, 5), round(x1, 5), round(y1, 5))


def clean_text(text: str) -> str:
    """Saltos de línea uniformes y sin caracteres nulos; la limpieza fina es del PR 2."""
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
