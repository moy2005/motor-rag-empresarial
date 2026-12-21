"""Ninguna plantilla trae lo que la CSP bloquea (fase 9): así una regresión falla aquí y no
en el navegador de alguien."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = sorted(
    p for folder in (ROOT / "ui" / "templates", ROOT / "src") for p in folder.rglob("*.html")
)
FORBIDDEN = {
    "script en línea": re.compile(r"<script(?![^>]*\bsrc=)[^>]*>", re.IGNORECASE),
    "estilo en línea": re.compile(r"<style\b|\sstyle=", re.IGNORECASE),
    "manejador on…": re.compile(r"\son[a-z]+=", re.IGNORECASE),
    "hx-on": re.compile(r"\shx-on", re.IGNORECASE),
    "javascript:": re.compile(r"javascript:", re.IGNORECASE),
}


def test_there_are_templates() -> None:
    assert len(TEMPLATES) > 20


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda p: str(p.relative_to(ROOT)))
def test_nothing_inline(template: Path) -> None:
    text = template.read_text(encoding="utf-8")
    found = [name for name, pattern in FORBIDDEN.items() if pattern.search(text)]
    assert found == []
