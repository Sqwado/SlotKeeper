"""Suggestions près d'un .exe (icône / dossiers save) — hors plateformes type Steam."""

from __future__ import annotations

from pathlib import Path

_ICON_NAMES = (
    "icon.png",
    "icon.ico",
    "logo.png",
    "logo.ico",
    "game.png",
    "cover.png",
)
_SAVE_DIR_NAMES = (
    "save",
    "saves",
    "Save",
    "Saves",
    "savedata",
    "SaveData",
    "Saved",
    "profile",
    "profiles",
    "userdata",
    "UserData",
)
_SAVE_NAME_TOKENS = ("save", "profile", "slot", "user")


def suggest_icon_near_exe(exe_path: str) -> str:
    exe = Path(str(exe_path or "").strip())
    if exe.suffix.lower() != ".exe":
        return ""
    folder = exe.parent
    stem = exe.stem
    candidates = [folder / name for name in _ICON_NAMES]
    candidates.extend(
        [
            folder / f"{stem}.png",
            folder / f"{stem}.ico",
            folder / f"{stem}.jpg",
        ]
    )
    for path in candidates:
        if path.is_file():
            return str(path)
    return ""


def _named_save_dirs(folder: Path, *, limit: int) -> list[str]:
    found: list[str] = []
    for name in _SAVE_DIR_NAMES:
        path = folder / name
        if path.is_dir():
            found.append(str(path))
        if len(found) >= limit:
            break
    return found


def _token_save_dirs(folder: Path, *, limit: int, already: set[str]) -> list[str]:
    found: list[str] = []
    try:
        children = list(folder.iterdir())
    except OSError:
        return found
    for child in children:
        if not child.is_dir():
            continue
        path = str(child)
        if path in already:
            continue
        lower = child.name.lower()
        if any(token in lower for token in _SAVE_NAME_TOKENS):
            found.append(path)
        if len(found) >= limit:
            break
    return found


def suggest_save_paths_near_exe(exe_path: str, *, limit: int = 6) -> list[str]:
    """Dossiers / fichiers save plausibles à côté de l'exe (pas de scan launcher)."""
    exe = Path(str(exe_path or "").strip())
    if not exe.name:
        return []
    folder = exe.parent if exe.suffix else exe
    if not folder.is_dir():
        return []
    found = _named_save_dirs(folder, limit=limit)
    if len(found) >= limit:
        return found
    remaining = limit - len(found)
    found.extend(
        _token_save_dirs(folder, limit=remaining, already=set(found))
    )
    return found
