"""Páginas extraídas: texto y cajas con coordenadas normalizadas de 0 a 1, desde arriba a la
izquierda. Las cajas sirven después para resaltar el pasaje citado (fase 7)."""

from dataclasses import dataclass
from typing import Any

# Una página con menos caracteres visibles que esto probablemente es una imagen: pide OCR.
OCR_MIN_CHARS = 20


class ExtractionMethod:
    PDF_TEXT = "pdf-text"
    MARKDOWN = "markdown"
    # Word convertido a PDF con LibreOffice: páginas y coordenadas reales.
    DOCX_PDF = "docx-pdf"
    # Solo texto, en una página: cuando no hay extractor aislado (plan gratuito, ADR 0017).
    DOCX_TEXT = "docx-text"
    OCR = "ocr"


# Métodos cuyas páginas casi vacías probablemente son imágenes.
_LAYOUT = {ExtractionMethod.PDF_TEXT, ExtractionMethod.DOCX_PDF}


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
        return self.method in _LAYOUT and needs_ocr(self.text)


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


# ---- Transporte entre el extractor aislado y el worker (JSON) --------------------------------


def page_to_dict(page: ExtractedPage) -> dict[str, Any]:
    return {
        "number": page.number,
        "text": page.text,
        "method": page.method,
        "width": page.width,
        "height": page.height,
        "boxes": [[b.text, b.x0, b.y0, b.x1, b.y1] for b in page.boxes],
    }


def page_from_dict(data: dict[str, Any]) -> ExtractedPage:
    """Valida lo que llega: un número o una caja fuera de rango es un error, no un dato."""
    number = data["number"]
    if not isinstance(number, int) or number < 1:
        raise ValueError(number)
    return ExtractedPage(
        number=number,
        text=str(data["text"]),
        method=str(data["method"]),
        width=_size(data.get("width")),
        height=_size(data.get("height")),
        boxes=tuple(
            TextBox(str(text), float(x0), float(y0), float(x1), float(y1))
            for text, x0, y0, x1, y1 in data.get("boxes", [])
        ),
    )


def _size(value: object) -> float | None:
    if value is None:
        return None
    if not isinstance(value, int | float) or value <= 0:
        raise ValueError(value)
    return float(value)
