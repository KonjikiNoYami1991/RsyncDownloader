"""Contrasto dei temi secondo WCAG 2.1: testo >= 4.5:1, componenti e focus >= 3:1."""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from rsyncdl.theme import PALETTES


def _lum(hexcolor: str) -> float:
    h = hexcolor.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


TEXT_PAIRS = [("text", bg) for bg in ("window", "surface", "input", "alt", "hover")]
TEXT_PAIRS += [("muted", bg) for bg in ("window", "surface", "input", "alt")]
TEXT_PAIRS += [("sel_text", "sel"), ("accent_text", "accent"), ("accent_text", "accent_hover")]
TEXT_PAIRS += [(k, "surface") for k in ("ok", "warn", "err", "link")]
UI_PAIRS = [("focus", "surface"), ("focus", "window"), ("accent", "surface"), ("strong_border", "input")]


@pytest.mark.parametrize("theme", sorted(PALETTES))
def test_contrast(theme):
    c = PALETTES[theme]
    minimum_text = 7.0 if theme == "contrast" else 4.5
    for fg, bg in TEXT_PAIRS:
        assert contrast(c[fg], c[bg]) >= minimum_text, (theme, fg, bg, round(contrast(c[fg], c[bg]), 2))
    for fg, bg in UI_PAIRS:
        assert contrast(c[fg], c[bg]) >= 3.0, (theme, fg, bg, round(contrast(c[fg], c[bg]), 2))
