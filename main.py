"""Point d'entrée SlotKeeper."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def _configure_qt_plugin_path() -> None:
    """Assure que Qt trouve qwindows.dll (dev + exe PyInstaller)."""
    candidates: list[Path] = []

    if getattr(sys, "frozen", False):
        meipass = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        candidates.extend(
            [
                meipass / "PySide6" / "plugins",
                meipass / "PySide6" / "Qt6" / "plugins",
                meipass / "PySide6" / "Qt" / "plugins",
                meipass / "qt6" / "plugins",
                meipass / "plugins",
            ]
        )
    else:
        try:
            import PySide6

            pyside_root = Path(PySide6.__file__).resolve().parent
            candidates.extend(
                [
                    pyside_root / "plugins",
                    pyside_root / "Qt6" / "plugins",
                    pyside_root / "Qt" / "plugins",
                ]
            )
        except ImportError:
            pass

    for plugins in candidates:
        platforms = plugins / "platforms"
        if platforms.exists():
            os.environ["QT_PLUGIN_PATH"] = str(plugins)
            os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = str(platforms)
            return


ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_configure_qt_plugin_path()

from PySide6.QtCore import QLockFile, Qt
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from core.config_manager import APP_NAME, ConfigManager
from ui.i18n import set_language, tr
from ui.main_window import MainWindow, build_app_icon
from ui.styles import apply_theme

SINGLE_INSTANCE_KEY = "SlotKeeperSingleInstance"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="SlotKeeper")
    parser.add_argument(
        "--minimized",
        action="store_true",
        help="Démarre réduit dans la zone de notification Windows",
    )
    return parser.parse_args(argv)


def _lock_file_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / APP_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base / "slotkeeper.lock"


def _notify_existing_instance() -> bool:
    socket = QLocalSocket()
    socket.connectToServer(SINGLE_INSTANCE_KEY)
    if socket.waitForConnected(300):
        socket.write(b"show")
        socket.flush()
        socket.waitForBytesWritten(300)
        socket.disconnectFromServer()
        return True
    return False


def _acquire_instance_lock() -> QLockFile | None:
    """Retourne le lock tenu, ou None si une autre instance tourne déjà."""
    if _notify_existing_instance():
        return None
    lock = QLockFile(str(_lock_file_path()))
    lock.setStaleLockTime(30_000)
    if lock.tryLock(100):
        return lock
    lock.removeStaleLockFile()
    if lock.tryLock(100):
        return lock
    if _notify_existing_instance():
        return None
    QMessageBox.warning(None, "SlotKeeper", "SlotKeeper est déjà en cours d'exécution.")
    return None


def _setup_ipc(server: QLocalServer, window: MainWindow) -> None:
    def _on_ipc_connection() -> None:
        client = server.nextPendingConnection()
        if client is None:
            return

        def _read() -> None:
            _ = client.readAll()
            window._show_from_tray()  # noqa: SLF001
            client.disconnectFromServer()

        client.readyRead.connect(_read)

    server.newConnection.connect(_on_ipc_connection)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    # Évite les micro-fenêtres natives quand un enfant est créé avant reparentage.
    QApplication.setAttribute(
        Qt.ApplicationAttribute.AA_DontCreateNativeWidgetSiblings, True
    )
    app = QApplication(sys.argv)
    app.setApplicationName("SlotKeeper")
    app.setOrganizationName("SlotKeeper")
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(build_app_icon())

    lock = _acquire_instance_lock()
    if lock is None:
        return 0

    server = QLocalServer()
    QLocalServer.removeServer(SINGLE_INSTANCE_KEY)
    server.listen(SINGLE_INSTANCE_KEY)

    config = ConfigManager()
    set_language(str(config.app_settings.get("language", "system")))
    apply_theme(app, str(config.app_settings.get("theme", "system")))

    start_minimized = bool(args.minimized)
    if start_minimized and not QSystemTrayIcon.isSystemTrayAvailable():
        start_minimized = False

    first_run = not config.active_user or not config.sftp.get("host")
    if first_run:
        start_minimized = False

    window = MainWindow(config, start_minimized=start_minimized)

    def _on_system_color_scheme_changed(_scheme) -> None:
        if str(config.app_settings.get("theme", "system")).lower() in ("", "system"):
            apply_theme(app, "system")

    try:
        app.styleHints().colorSchemeChanged.connect(_on_system_color_scheme_changed)
    except RuntimeError:
        pass

    _setup_ipc(server, window)

    if first_run:
        QMessageBox.information(window, tr("welcome.title"), tr("welcome.body"))
        window._open_settings()  # noqa: SLF001

    code = app.exec()
    lock.unlock()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
