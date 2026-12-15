"""El sistema de diseño cumple sus propias reglas (ADR 0012, PLAN sección 8)."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOKENS = ROOT / "ui" / "static" / "css" / "tokens.css"
PAIR = re.compile(r"--color-([\w-]+):\s*light-dark\((#[0-9A-Fa-f]{6}),\s*(#[0-9A-Fa-f]{6})\)")
HEX = re.compile(r"#[0-9A-Fa-f]{3,8}\b")


def _luminance(hex_color: str) -> float:
    channels = [int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(a: str, b: str) -> float:
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _palette(theme: int) -> dict[str, str]:
    return {name: pair[theme] for name, *pair in PAIR.findall(TOKENS.read_text(encoding="utf-8"))}


def test_contrast_formula_matches_wcag() -> None:
    assert round(contrast("#000000", "#FFFFFF"), 1) == 21.0


@pytest.mark.parametrize("theme", [0, 1], ids=["claro", "oscuro"])
@pytest.mark.parametrize("ground", ["canvas", "surface", "panel"])
@pytest.mark.parametrize("text", ["ink", "ink-2", "accent", "ok", "warn", "err", "info"])
def test_text_colors_reach_aa(theme: int, ground: str, text: str) -> None:
    palette = _palette(theme)
    assert contrast(palette[text], palette[ground]) >= 4.5


@pytest.mark.parametrize("theme", [0, 1], ids=["claro", "oscuro"])
@pytest.mark.parametrize("ground", ["canvas", "surface", "panel"])
def test_control_borders_reach_3_to_1(theme: int, ground: str) -> None:
    palette = _palette(theme)
    assert contrast(palette["control"], palette[ground]) >= 3


@pytest.mark.parametrize("theme", [0, 1], ids=["claro", "oscuro"])
@pytest.mark.parametrize(
    ("text", "ground"),
    [
        ("on-evidence", "evidence"),
        ("on-accent", "accent"),
        ("on-ink", "ink"),
        ("on-rail", "rail"),
        ("on-rail-2", "rail"),
        ("on-rail", "rail-hover"),
        ("on-rail-2", "rail-hover"),
    ],
)
def test_text_on_filled_backgrounds(theme: int, text: str, ground: str) -> None:
    palette = _palette(theme)
    assert contrast(palette[text], palette[ground]) >= 4.5


@pytest.mark.parametrize("theme", [0, 1], ids=["claro", "oscuro"])
def test_evidence_rule_is_visible_on_the_page(theme: int) -> None:
    palette = _palette(theme)
    assert contrast(palette["evidence-rule"], palette["surface"]) >= 3


def test_colors_live_only_in_tokens() -> None:
    offenders = []
    for path in [
        *(ROOT / "ui" / "static" / "css").glob("*.css"),
        *(ROOT / "ui" / "templates").rglob("*.html"),
    ]:
        if path == TOKENS:
            continue
        offenders += [
            f"{path.relative_to(ROOT)}: {m}" for m in HEX.findall(path.read_text(encoding="utf-8"))
        ]
    assert offenders == []


def test_templates_have_no_inline_styles() -> None:
    offenders = [
        str(p.relative_to(ROOT))
        for p in (ROOT / "ui" / "templates").rglob("*.html")
        if re.search(r"\sstyle=", p.read_text(encoding="utf-8"))
    ]
    assert offenders == []


def test_own_javascript_stays_small() -> None:
    lines = sum(
        len(p.read_text(encoding="utf-8").splitlines())
        for p in (ROOT / "ui" / "static" / "js").glob("*.js")
    )
    assert lines < 150
