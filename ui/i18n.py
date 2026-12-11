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


def _code_from_tag(tag: str | None) -> str | None:
    """Mappe une étiquette BCP-47 / locale (fr-FR, fr_FR, French…) vers fr|en."""
    raw = (tag or "").strip().lower().replace("_", "-")
    if not raw:
        return None
    primary = raw.split("-", 1)[0]
    if primary == "fr" or raw.startswith("french"):
        return "fr"
    if primary == "en" or raw.startswith("english"):
        return "en"
    return None


def _windows_ui_language() -> str | None:
    """Langue d'affichage Windows (plus fiable que QLocale seul, surtout en exe figé)."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes
    except ImportError:
        return None

    # LANGID primaire : 0x0C = French, 0x09 = English
    try:
        langid = int(ctypes.windll.kernel32.GetUserDefaultUILanguage())
        primary = langid & 0x3FF
        if primary == 0x0C:
            return "fr"
        if primary == 0x09:
            return "en"
    except (AttributeError, OSError, ValueError):
        pass

    # Liste préférée (ex. fr-FR\0en-US\0\0)
    try:
        kernel32 = ctypes.windll.kernel32
        mui_language_name = 0x8
        num = wintypes.ULONG()
        size = wintypes.ULONG(0)
        get_langs = kernel32.GetUserPreferredUILanguages
        if not get_langs(mui_language_name, ctypes.byref(num), None, ctypes.byref(size)):
            return None
        if size.value <= 1:
            return None
        buf = ctypes.create_unicode_buffer(size.value)
        if not get_langs(mui_language_name, ctypes.byref(num), buf, ctypes.byref(size)):
            return None
        first = buf.value.split("\0", 1)[0]
        return _code_from_tag(first)
    except (AttributeError, OSError, ValueError):
        return None


def _qt_ui_language() -> str | None:
    """Détection via QLocale : uiLanguages, puis name/bcp47, puis Language enum."""
    loc = QLocale.system()

    for tag in loc.uiLanguages():
        code = _code_from_tag(str(tag))
        if code:
            return code

    for tag in (loc.name(), loc.bcp47Name()):
        code = _code_from_tag(str(tag))
        if code:
            return code

    lang = loc.language()
    if lang == QLocale.Language.French:
        return "fr"
    if lang == QLocale.Language.English:
        return "en"
    return None


def system_language() -> str:
    """Retourne 'fr' ou 'en' selon la langue d'affichage système."""
    for detector in (_windows_ui_language, _qt_ui_language):
        code = detector()
        if code in SUPPORTED:
            return code
    return DEFAULT_LANG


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
