"""Presupuesto de peso (PLAN, fase 9): el JavaScript de toda la aplicación, comprimido."""

import gzip
import re
from pathlib import Path

from django.conf import settings

UI = Path(settings.BASE_DIR) / "ui"
MAX_SCRIPT_BYTES = 40 * 1024


def test_all_scripts_fit_in_the_budget() -> None:
    weights = {
        path.relative_to(UI).as_posix(): len(gzip.compress(path.read_bytes()))
        for path in (UI / "static").rglob("*.js")
    }
    assert weights
    assert sum(weights.values()) < MAX_SCRIPT_BYTES, weights


def test_every_script_comes_from_our_static_files() -> None:
    """Si una plantilla cargara otro script, el presupuesto no lo contaría."""
    templates = [
        *(UI / "templates").rglob("*.html"),
        *Path(settings.BASE_DIR, "src").rglob("*.html"),
    ]
    for template in templates:
        for script in re.findall(r"<script[^>]*>", template.read_text(encoding="utf-8")):
            assert re.search(r"""src="\{% static '[^']+\.js' %\}\"""", script), (template, script)
