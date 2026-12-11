"""Intégration Windows : démarrage automatique via le registre HKCU\\...\\Run."""

from __future__ import annotations

import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "SlotKeeper"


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


def set_start_with_windows(enabled: bool) -> str | None:
    """Active/désactive le démarrage Windows. Retourne la commande écrite si activé."""
    try:
        import winreg
    except ImportError as exc:
        raise RuntimeError("Le module winreg n'est disponible que sous Windows.") from exc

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
