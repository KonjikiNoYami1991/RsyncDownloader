"""Traduzioni di RsyncDownloader: italiano (lingua sorgente) e inglese.

Le frasi nel codice sono in italiano e passano da ``_()``; ``i18n_en.EN`` contiene la
traduzione inglese di ciascuna. La lingua si sceglie da sola in base al sistema (italiano se
il sistema è in italiano, altrimenti inglese) e si può forzare con ``set_language`` o con la
variabile d'ambiente RSYNCDL_LANG=it|en. ``tests/test_i18n.py`` verifica che ogni frase
marcata con ``_()`` o ``N_()`` abbia la sua traduzione.
"""

from __future__ import annotations

import locale
import os
import sys

SUPPORTED = ("it", "en")
_lang: str | None = None


def N_(text: str) -> str:  # convenzione gettext
    """Marca una frase da tradurre più tardi (es. in una tabella di costanti)."""
    return text


def _from_tag(tag: str | None) -> str | None:
    if not tag:
        return None
    tag = tag.strip().lower()
    if tag in ("c", "posix", "c.utf-8"):
        return None
    return "it" if tag.startswith("it") else "en"


def detect_language() -> str:
    """Lingua del sistema: 'it' se italiano, altrimenti 'en'."""
    forced = _from_tag(os.environ.get("RSYNCDL_LANG"))
    if forced:
        return forced
    for var in ("LC_ALL", "LC_MESSAGES", "LANGUAGE", "LANG"):
        found = _from_tag((os.environ.get(var) or "").split(":")[0])
        if found:
            return found
    if sys.platform == "win32":
        try:
            import ctypes

            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            return "it" if (lang_id & 0x3FF) == 0x10 else "en"  # 0x10 = LANG_ITALIAN
        except (AttributeError, OSError):
            pass
    try:
        found = _from_tag(locale.getlocale()[0])
        if found:
            return found
    except (ValueError, TypeError):
        pass
    return "en"


def set_language(lang: str) -> str:
    """'auto', 'it' o 'en'. Restituisce la lingua effettiva."""
    global _lang
    _lang = lang if lang in SUPPORTED else detect_language()
    return _lang


def get_language() -> str:
    return _lang or set_language("auto")


def _(msgid: str, /, **kwargs: object) -> str:
    """Traduce ``msgid`` nella lingua attiva e sostituisce i segnaposto {nome}."""
    if get_language() == "en":
        from .i18n_en import EN

        msgid = EN.get(msgid, msgid)
    return msgid.format(**kwargs) if kwargs else msgid
