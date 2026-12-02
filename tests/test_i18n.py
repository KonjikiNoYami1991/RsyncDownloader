"""Ogni frase marcata con _() o N_() deve avere la traduzione inglese con gli stessi segnaposto."""

from __future__ import annotations

import ast
import string
from pathlib import Path

from rsyncdl import i18n
from rsyncdl.i18n_en import EN

SRC = Path(__file__).resolve().parent.parent / "rsyncdl"


def marked_strings() -> dict[str, str]:
    found: dict[str, str] = {}
    for py in sorted(SRC.glob("*.py")):
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("_", "N_")
                    and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                found[node.args[0].value] = f"{py.name}:{node.lineno}"
    return found


def fields(s: str) -> set[str]:
    return {f for _t, f, _s, _c in string.Formatter().parse(s) if f}


def test_every_string_translated():
    missing = {k: where for k, where in marked_strings().items() if k not in EN}
    assert not missing, "Frasi senza traduzione:\n" + "\n".join(f"{w}: {k!r}" for k, w in missing.items())


def test_placeholders_match():
    for it, en in EN.items():
        assert fields(it) == fields(en), (it, en)


def test_no_stale_translations():
    stale = set(EN) - set(marked_strings())
    assert not stale, f"Traduzioni non più usate: {sorted(stale)[:10]}"


def test_switch_language():
    i18n.set_language("en")
    try:
        assert i18n._("Annullato.") == "Cancelled."
        assert i18n._("Errore rsync {rc}: {text}", rc=23, text="x") == "rsync error 23: x"
    finally:
        i18n.set_language("it")
    assert i18n._("Annullato.") == "Annullato."


def test_detect_language(monkeypatch):
    for var in ("LC_ALL", "LC_MESSAGES", "LANGUAGE", "LANG", "RSYNCDL_LANG"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("LANG", "it_IT.UTF-8")
    assert i18n.detect_language() == "it"
    monkeypatch.setenv("LANG", "de_DE.UTF-8")
    assert i18n.detect_language() == "en"
    monkeypatch.setenv("RSYNCDL_LANG", "it")
    assert i18n.detect_language() == "it"
