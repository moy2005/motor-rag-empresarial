"""Código QR en SVG para configurar la app de autenticación, generado en el servidor."""

import importlib
from typing import Any


def qr_svg(data: str) -> str:
    """SVG del código QR, o cadena vacía si la librería `segno` no está instalada.

    Sin QR la persona escribe la clave a mano en su app; la página la muestra siempre.
    """
    try:
        segno: Any = importlib.import_module("segno")
    except ImportError:
        return ""
    svg: str = segno.make(data, error="m").svg_inline(
        scale=5, border=2, dark="#151515", light="#FFFFFF", omitsize=True
    )
    return svg
