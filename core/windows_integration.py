"""Intégration Windows : démarrage automatique via le registre HKCU\\...\\Run."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

logger = logging.getLogger("slotkeeper.windows")

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "SlotKeeper"
_STARTUP_SUFFIXES = {".lnk", ".url", ".bat", ".cmd"}


def get_app_executable() -> str:
    """Retourne la commande de lancement quotée (script Python ou .exe PyInstaller)."""
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}"'
    main_py = Path(__file__).resolve().parent.parent / "main.py"
    return f'"{Path(sys.executable).resolve()}" "{main_py}"'


def get_autostart_command() -> str:
    """Commande Run : toujours en mode tray au boot Windows."""
    return f"{get_app_executable()} --minimized"


def is_start_with_windows_enabled() -> bool:
    try:
        import winreg
    except ImportError:
        return False

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
            return bool(value)
    except FileNotFoundError:
        return False
    except OSError:
        return False


def get_registered_autostart_command() -> str | None:
    try:
        import winreg
    except ImportError:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
            return str(value) if value else None
    except OSError:
        return None


def _command_mentions_slotkeeper(command: str) -> bool:
    lower = command.lower()
    return ("slotkeeper.exe" in lower) or ("slotkeeper" in lower and "main.py" in lower)


def _should_purge_run_value(name: str, value: object, *, keep_canonical: bool) -> bool:
    if name == VALUE_NAME and keep_canonical:
        return False
    return isinstance(value, str) and _command_mentions_slotkeeper(value)


def _delete_run_value(key: object, name: str, removed: list[str]) -> bool:
    """Supprime une valeur Run. True si l'index d'énumération doit avancer."""
    try:
        import winreg

        winreg.DeleteValue(key, name)  # type: ignore[arg-type]
        removed.append(name)
        logger.info("Purged duplicate Run entry: %s", name)
        return False
    except OSError:
        return True


def _purge_run_values(*, keep_canonical: bool) -> list[str]:
    try:
        import winreg
    except ImportError:
        return []

    removed: list[str] = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_ALL_ACCESS) as key:
            index = 0
            while True:
                try:
                    name, value, _ = winreg.EnumValue(key, index)
                except OSError:
                    break
                if not _should_purge_run_value(name, value, keep_canonical=keep_canonical):
                    index += 1
                    continue
                if _delete_run_value(key, name, removed):
                    index += 1
    except OSError as exc:
        logger.warning("purge Run entries failed: %s", exc)
    return removed


def _startup_folders() -> list[Path]:
    folders: list[Path] = []
    for env_name in ("APPDATA", "PROGRAMDATA"):
        raw = os.environ.get(env_name)
        if not raw:
            continue
        folders.append(
            Path(raw) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
        )
    return folders


def _is_slotkeeper_startup_link(link: Path) -> bool:
    return (
        link.suffix.lower() in _STARTUP_SUFFIXES
        and "slotkeeper" in link.name.lower()
    )


def _try_remove_link(link: Path, removed: list[str]) -> None:
    try:
        link.unlink(missing_ok=True)
        removed.append(str(link))
        logger.info("Removed startup shortcut: %s", link)
    except OSError:
        pass


def _purge_startup_shortcuts() -> list[str]:
    removed: list[str] = []
    for folder in _startup_folders():
        if not folder.is_dir():
            continue
        for link in folder.glob("*"):
            if _is_slotkeeper_startup_link(link):
                _try_remove_link(link, removed)
    return removed


def purge_duplicate_autostart_entries(*, keep_canonical: bool = True) -> list[str]:
    """Supprime les entrées Run orphelines / doublons qui lancent SlotKeeper."""
    removed = _purge_run_values(keep_canonical=keep_canonical)
    removed.extend(_purge_startup_shortcuts())
    return removed


def set_start_with_windows(enabled: bool) -> str | None:
    """Active/désactive le démarrage Windows. Retourne la commande écrite si activé."""
    try:
        import winreg
    except ImportError as exc:
        raise RuntimeError("Le module winreg n'est disponible que sous Windows.") from exc

    purge_duplicate_autostart_entries(keep_canonical=enabled)

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            command = get_autostart_command()
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command)
            return command
        try:
            winreg.DeleteValue(key, VALUE_NAME)
        except FileNotFoundError:
            pass
        return None


def ensure_single_autostart(enabled: bool | None = None) -> None:
    """Réécrit l'entrée canonique si activée, et purge les doublons."""
    if enabled is None:
        enabled = is_start_with_windows_enabled()
    if enabled:
        set_start_with_windows(True)
    else:
        purge_duplicate_autostart_entries(keep_canonical=True)
