"""Internationalisation légère (FR / EN) avec suivi de la langue système.

Les textes sont dans ui/locales/<lang>.json — un fichier par langue.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PySide6.QtCore import QLocale

DEFAULT_LANG = "fr"
SUPPORTED = ("fr", "en")

# Langue active résolue ("fr" | "en")
_current: str = DEFAULT_LANG
_cache: dict[str, dict[str, str]] = {}


def _locales_dir() -> Path:
    if getattr(sys, "frozen", False):
        meipass = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        bundled = meipass / "ui" / "locales"
        if bundled.is_dir():
            return bundled
    return Path(__file__).resolve().parent / "locales"


def _load_language(lang: str) -> dict[str, str]:
    if lang in _cache:
        return _cache[lang]
    path = _locales_dir() / f"{lang}.json"
    data: dict[str, str] = {}
    if path.is_file():
        with path.open("r", encoding="utf-8") as handle:
            loaded = json.load(handle)
        if isinstance(loaded, dict):
            data = {str(k): str(v) for k, v in loaded.items()}
    _cache[lang] = data
    return data


def system_language() -> str:
    """Retourne 'fr' ou 'en' selon la locale Windows / Qt."""
    lang = QLocale.system().language()
    if lang == QLocale.Language.French:
        return "fr"
    return "en"


def resolve_language(preference: str | None) -> str:
    pref = (preference or "system").strip().lower()
    if pref in SUPPORTED:
        return pref
    return system_language()


def set_language(preference: str | None) -> str:
    """Applique la préférence et retourne la langue résolue."""
    global _current
    _current = resolve_language(preference)
    _load_language(_current)
    return _current


def current_language() -> str:
    return _current


def tr(key: str, **kwargs: object) -> str:
    """Traduit une clé ; repli FR puis clé brute."""
    table = _load_language(_current)
    text = table.get(key)
    if text is None and _current != DEFAULT_LANG:
        text = _load_language(DEFAULT_LANG).get(key)
    if text is None:
        text = key
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, ValueError):
            return text
    return text
