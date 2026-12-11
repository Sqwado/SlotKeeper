"""Internationalisation légère (FR / EN) avec suivi de la langue système.

Source éditable : ui/locales/<lang>.json
Fallback exe : ui/locale_bundle.py (généré par scripts/sync_locale_bundle.py)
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


def _candidate_locale_dirs() -> list[Path]:
    dirs: list[Path] = []
    here = Path(__file__).resolve().parent
    dirs.append(here / "locales")

    if getattr(sys, "frozen", False):
        meipass = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        exe_dir = Path(sys.executable).resolve().parent
        dirs.extend(
            [
                meipass / "ui" / "locales",
                meipass / "locales",
                exe_dir / "ui" / "locales",
                exe_dir / "locales",
            ]
        )
    return dirs


def _load_from_json(lang: str) -> dict[str, str] | None:
    for base in _candidate_locale_dirs():
        path = base / f"{lang}.json"
        if not path.is_file():
            continue
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(loaded, dict):
            return {str(k): str(v) for k, v in loaded.items()}
    return None


def _load_from_bundle(lang: str) -> dict[str, str] | None:
    try:
        from ui.locale_bundle import BUNDLE
    except Exception:
        return None
    table = BUNDLE.get(lang)
    if isinstance(table, dict) and table:
        return {str(k): str(v) for k, v in table.items()}
    return None


def _load_language(lang: str) -> dict[str, str]:
    if lang in _cache:
        return _cache[lang]
    data = _load_from_json(lang) or _load_from_bundle(lang) or {}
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
    _cache.clear()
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
