"""Feuilles de style QSS — thèmes sombre / clair + suivi système."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen
from PySide6.QtWidgets import QApplication


def _assets_ui_dir() -> Path:
    """Dossier des icônes UI (dev, PyInstaller _MEIPASS, ou cache généré)."""
    here = Path(__file__).resolve().parent
    meipass = getattr(sys, "_MEIPASS", None)
    candidates: list[Path] = []
    if meipass:
        candidates.append(Path(meipass) / "assets" / "ui")
    candidates.append(here.parent / "assets" / "ui")
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "assets" / "ui")
    for path in candidates:
        if path.is_dir() and (path / "chevron-down-dark.png").is_file():
            return path
    # Fallback : générer dans %APPDATA%\\SlotKeeper\\ui-icons
    cache = Path(os.environ.get("APPDATA") or Path.home()) / "SlotKeeper" / "ui-icons"
    _ensure_control_icons(cache)
    return cache


def _ensure_control_icons(out_dir: Path) -> None:
    """Crée les PNG chevron/+/- si absents (build CI sans assets/ui)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    specs: list[tuple[str, str, str]] = [
        ("chevron-down-dark.png", "down", "#C5D0DC"),
        ("chevron-down-light.png", "down", "#3D4A5C"),
        ("plus-dark.png", "plus", "#C5D0DC"),
        ("plus-light.png", "plus", "#3D4A5C"),
        ("minus-dark.png", "minus", "#C5D0DC"),
        ("minus-light.png", "minus", "#3D4A5C"),
    ]
    for name, kind, color in specs:
        path = out_dir / name
        if path.is_file():
            continue
        _write_icon_png(path, kind, color)


def _write_icon_png(path: Path, kind: str, color: str, size: int = 16) -> None:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color), 1.9)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    m = size / 2
    if kind == "down":
        painter.drawPolyline(
            [QPointF(m - 4.2, m - 1.6), QPointF(m, m + 2.6), QPointF(m + 4.2, m - 1.6)]
        )
    elif kind == "plus":
        a = 4.2
        painter.drawLine(QPointF(m - a, m), QPointF(m + a, m))
        painter.drawLine(QPointF(m, m - a), QPointF(m, m + a))
    elif kind == "minus":
        a = 4.2
        painter.drawLine(QPointF(m - a, m), QPointF(m + a, m))
    painter.end()
    img.save(str(path))


def _qss_url(path: Path) -> str:
    return path.resolve().as_posix()


def _with_control_icon_urls(sheet: str, theme: str) -> str:
    ui = _assets_ui_dir()
    suffix = "dark" if theme == "dark" else "light"
    mapping = {
        "__CHEVRON_DOWN__": _qss_url(ui / f"chevron-down-{suffix}.png"),
        "__SPIN_PLUS__": _qss_url(ui / f"plus-{suffix}.png"),
        "__SPIN_MINUS__": _qss_url(ui / f"minus-{suffix}.png"),
    }
    for key, value in mapping.items():
        sheet = sheet.replace(key, value)
    return sheet

DARK_STYLESHEET = """
* {
    font-family: "Segoe UI", "Cascadia Sans", sans-serif;
    font-size: 13px;
    color: #E8ECF1;
}

QMainWindow, QDialog, QMessageBox {
    background-color: #12151A;
}

QWidget#centralHost, QWidget#listHost {
    background-color: #12151A;
}

QLabel {
    background: transparent;
    border: none;
}

QLabel#titleLabel {
    font-size: 22px;
    font-weight: 600;
    color: #F2F5F8;
    background: transparent;
}

QLabel#sectionLabel {
    font-size: 14px;
    font-weight: 600;
    color: #9AA7B5;
    letter-spacing: 0.06em;
    padding-top: 8px;
    padding-bottom: 4px;
    background: transparent;
}

QLabel#mutedLabel {
    color: #8B97A6;
    background: transparent;
}

QLabel#statusOk {
    color: #3DDC97;
    font-weight: 600;
    background: transparent;
}

QLabel#statusDiff {
    color: #F0B429;
    font-weight: 600;
    background: transparent;
}

QLabel#statusRunning {
    color: #5B9DFF;
    font-weight: 600;
    background: transparent;
}

QLabel#statusUnlinked {
    color: #A78BFA;
    font-weight: 600;
    background: transparent;
}

QFrame#gameCard {
    background-color: #1A1F27;
    border: 1px solid #2A3340;
    border-radius: 12px;
}

QFrame#gameCard:hover {
    border-color: #3D4A5C;
    background-color: #1E2430;
}

QLabel#gameIcon {
    background: transparent;
    border: none;
}

QListWidget#pathList,
QFrame#pathList {
    background-color: #171C24;
    border: 1px solid #2A3340;
    border-radius: 10px;
    padding: 2px;
    outline: none;
}

QWidget#pathListHost {
    background: transparent;
}

QListWidget#pathList::item {
    background: transparent;
    border: none;
    border-radius: 8px;
    margin: 1px 0;
}

QListWidget#pathList::item:selected {
    background-color: #243041;
}

QListWidget#pathList::item:hover {
    background-color: #1E2430;
}

QFrame#pathRow {
    background: transparent;
    border: none;
    border-radius: 8px;
}

QFrame#pathRow:hover {
    background-color: #1E2430;
}

QFrame#pathRow[selected="true"] {
    background-color: #243041;
}

QLabel#pathRowTitle {
    font-size: 13px;
    font-weight: 600;
    color: #E8ECF1;
    background: transparent;
    border: none;
}

QLabel#pathRowSub {
    font-size: 11px;
    color: #8B97A8;
    background: transparent;
    border: none;
}

QLabel#pathRowBadge {
    font-size: 10px;
    font-weight: 600;
    color: #7EB6FF;
    background-color: #1A2740;
    border: 1px solid #2F6FED;
    border-radius: 6px;
    padding: 1px 7px;
}

QPushButton#pathListButton {
    padding: 6px 10px;
    font-size: 12px;
}

QPushButton#sortColumnButton {
    background-color: transparent;
    border: 1px solid #2A3340;
    border-radius: 8px;
    padding: 7px 12px;
    color: #9AA7B8;
    font-weight: 500;
}

QPushButton#sortColumnButton:hover {
    color: #E8ECF1;
    border-color: #3D4A5C;
    background-color: #1E2430;
}

QPushButton#sortColumnButton[sortActive="true"] {
    color: #E8ECF1;
    border-color: #2F6FED;
    background-color: #1A2740;
}

QFrame#metaPanel {
    background-color: #171C24;
    border: 1px solid #2A3340;
    border-radius: 10px;
}

QPushButton {
    background-color: #243041;
    border: 1px solid #354456;
    border-radius: 8px;
    padding: 8px 14px;
    color: #E8ECF1;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #2C3A4E;
    border-color: #4A5D73;
}

QPushButton:pressed {
    background-color: #1C2633;
}

QPushButton:disabled {
    background-color: #1A2028;
    color: #5C6775;
    border-color: #2A3340;
}

QPushButton#primaryButton {
    background-color: #2F6FED;
    border: 1px solid #3B7CFF;
    border-radius: 8px;
    color: #FFFFFF;
}

QPushButton#primaryButton:hover {
    background-color: #3B7CFF;
}

QPushButton#dangerButton {
    background-color: #8B2E2E;
    border: 1px solid #A33A3A;
    border-radius: 8px;
}

QPushButton#dangerButton:hover {
    background-color: #A33A3A;
}

QPushButton#successButton {
    background-color: #1F6B4A;
    border: 1px solid #278A5E;
    border-radius: 8px;
}

QPushButton#successButton:hover {
    background-color: #278A5E;
}

QLineEdit, QSpinBox, QComboBox, QPlainTextEdit {
    background-color: #0F1318;
    border: 1px solid #2A3340;
    border-radius: 8px;
    padding: 7px 10px;
    selection-background-color: #2F6FED;
}

QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {
    border-color: #2F6FED;
}

QComboBox {
    padding-right: 28px;
}

QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: center right;
    border: none;
    width: 28px;
    background: transparent;
}

QComboBox::down-arrow {
    image: url(__CHEVRON_DOWN__);
    width: 12px;
    height: 12px;
}

QComboBox QAbstractItemView {
    background-color: #1A1F27;
    border: 1px solid #2A3340;
    border-radius: 8px;
    selection-background-color: #2F6FED;
    outline: 0;
}

QSpinBox {
    padding-right: 28px;
}

QSpinBox::up-button, QSpinBox::down-button {
    subcontrol-origin: border;
    width: 22px;
    background: transparent;
    border: none;
}

QSpinBox::up-button {
    subcontrol-position: top right;
    margin-top: 2px;
    margin-right: 4px;
}

QSpinBox::down-button {
    subcontrol-position: bottom right;
    margin-bottom: 2px;
    margin-right: 4px;
}

QSpinBox::up-arrow {
    image: url(__SPIN_PLUS__);
    width: 11px;
    height: 11px;
}

QSpinBox::down-arrow {
    image: url(__SPIN_MINUS__);
    width: 11px;
    height: 11px;
}

QScrollArea {
    border: none;
    background: transparent;
}

QScrollArea > QWidget > QWidget {
    background: transparent;
}

QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 0;
}

QScrollBar::handle:vertical {
    background: #2A3340;
    border-radius: 5px;
    min-height: 30px;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}

/* Forme peinte dans SectionFrame (onglet lié) — pas de boîte QSS */
QWidget#sectionFrame {
    background: transparent;
    border: none;
}

QLabel#sectionTitle {
    background: transparent;
    border: none;
    color: #C5D0DC;
    font-size: 12px;
    font-weight: 600;
}

QStatusBar {
    background: #0F1318;
    border-top: 1px solid #2A3340;
    color: #8B97A6;
}

QToolTip {
    background-color: #1A1F27;
    color: #E8ECF1;
    border: 1px solid #3D4A5C;
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 12px;
}

QDialogButtonBox QPushButton {
    border-radius: 8px;
    min-width: 80px;
}
"""

LIGHT_STYLESHEET = """
* {
    font-family: "Segoe UI", "Cascadia Sans", sans-serif;
    font-size: 13px;
    color: #1B2430;
}

QMainWindow, QDialog, QMessageBox {
    background-color: #F4F6F9;
}

QWidget#centralHost, QWidget#listHost {
    background-color: #F4F6F9;
}

QLabel {
    background: transparent;
    border: none;
}

QLabel#titleLabel {
    font-size: 22px;
    font-weight: 600;
    color: #12151A;
    background: transparent;
}

QLabel#sectionLabel {
    font-size: 14px;
    font-weight: 600;
    color: #5C6B7A;
    letter-spacing: 0.06em;
    padding-top: 8px;
    padding-bottom: 4px;
    background: transparent;
}

QLabel#mutedLabel {
    color: #6B7A8A;
    background: transparent;
}

QLabel#statusOk {
    color: #1F8A5B;
    font-weight: 600;
    background: transparent;
}

QLabel#statusDiff {
    color: #B58100;
    font-weight: 600;
    background: transparent;
}

QLabel#statusRunning {
    color: #2F6FED;
    font-weight: 600;
    background: transparent;
}

QLabel#statusUnlinked {
    color: #7C5CF0;
    font-weight: 600;
    background: transparent;
}

QFrame#gameCard {
    background-color: #FFFFFF;
    border: 1px solid #D5DCE5;
    border-radius: 12px;
}

QFrame#gameCard:hover {
    border-color: #B8C4D2;
    background-color: #FAFBFC;
}

QLabel#gameIcon {
    background: transparent;
    border: none;
}

QListWidget#pathList,
QFrame#pathList {
    background-color: #F7F9FC;
    border: 1px solid #D5DCE5;
    border-radius: 10px;
    padding: 2px;
    outline: none;
}

QWidget#pathListHost {
    background: transparent;
}

QListWidget#pathList::item {
    background: transparent;
    border: none;
    border-radius: 8px;
    margin: 1px 0;
}

QListWidget#pathList::item:selected {
    background-color: #E8F0FE;
}

QListWidget#pathList::item:hover {
    background-color: #EEF2F7;
}

QFrame#pathRow {
    background: transparent;
    border: none;
    border-radius: 8px;
}

QFrame#pathRow:hover {
    background-color: #EEF2F7;
}

QFrame#pathRow[selected="true"] {
    background-color: #E8F0FE;
}

QLabel#pathRowTitle {
    font-size: 13px;
    font-weight: 600;
    color: #1B2430;
    background: transparent;
    border: none;
}

QLabel#pathRowSub {
    font-size: 11px;
    color: #6B7A8C;
    background: transparent;
    border: none;
}

QLabel#pathRowBadge {
    font-size: 10px;
    font-weight: 600;
    color: #1B4FBF;
    background-color: #E8F0FE;
    border: 1px solid #2F6FED;
    border-radius: 6px;
    padding: 1px 7px;
}

QPushButton#pathListButton {
    padding: 6px 10px;
    font-size: 12px;
}

QPushButton#sortColumnButton {
    background-color: transparent;
    border: 1px solid #D5DCE5;
    border-radius: 8px;
    padding: 7px 12px;
    color: #5B6B7C;
    font-weight: 500;
}

QPushButton#sortColumnButton:hover {
    color: #1B2430;
    border-color: #B8C4D2;
    background-color: #EEF2F7;
}

QPushButton#sortColumnButton[sortActive="true"] {
    color: #1B2430;
    border-color: #2F6FED;
    background-color: #E8F0FE;
}

QFrame#metaPanel {
    background-color: #FFFFFF;
    border: 1px solid #D5DCE5;
    border-radius: 10px;
}

QPushButton {
    background-color: #FFFFFF;
    border: 1px solid #C5CDD8;
    border-radius: 8px;
    padding: 8px 14px;
    color: #1B2430;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #EEF2F7;
    border-color: #A8B4C4;
}

QPushButton:pressed {
    background-color: #E2E8F0;
}

QPushButton:disabled {
    background-color: #F0F3F7;
    color: #9AA7B5;
    border-color: #D5DCE5;
}

QPushButton#primaryButton {
    background-color: #2F6FED;
    border: 1px solid #2F6FED;
    border-radius: 8px;
    color: #FFFFFF;
}

QPushButton#primaryButton:hover {
    background-color: #3B7CFF;
}

QPushButton#dangerButton {
    background-color: #D64545;
    border: 1px solid #D64545;
    border-radius: 8px;
    color: #FFFFFF;
}

QPushButton#dangerButton:hover {
    background-color: #E05555;
}

QPushButton#successButton {
    background-color: #1F8A5B;
    border: 1px solid #1F8A5B;
    border-radius: 8px;
    color: #FFFFFF;
}

QPushButton#successButton:hover {
    background-color: #22A06B;
}

QLineEdit, QSpinBox, QComboBox, QPlainTextEdit {
    background-color: #FFFFFF;
    border: 1px solid #C5CDD8;
    border-radius: 8px;
    padding: 7px 10px;
    selection-background-color: #2F6FED;
    color: #1B2430;
}

QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {
    border-color: #2F6FED;
}

QComboBox {
    padding-right: 28px;
}

QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: center right;
    border: none;
    width: 28px;
    background: transparent;
}

QComboBox::down-arrow {
    image: url(__CHEVRON_DOWN__);
    width: 12px;
    height: 12px;
}

QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    border: 1px solid #C5CDD8;
    border-radius: 8px;
    selection-background-color: #2F6FED;
    selection-color: #FFFFFF;
    outline: 0;
}

QSpinBox {
    padding-right: 28px;
}

QSpinBox::up-button, QSpinBox::down-button {
    subcontrol-origin: border;
    width: 22px;
    background: transparent;
    border: none;
}

QSpinBox::up-button {
    subcontrol-position: top right;
    margin-top: 2px;
    margin-right: 4px;
}

QSpinBox::down-button {
    subcontrol-position: bottom right;
    margin-bottom: 2px;
    margin-right: 4px;
}

QSpinBox::up-arrow {
    image: url(__SPIN_PLUS__);
    width: 11px;
    height: 11px;
}

QSpinBox::down-arrow {
    image: url(__SPIN_MINUS__);
    width: 11px;
    height: 11px;
}

QScrollArea {
    border: none;
    background: transparent;
}

QScrollArea > QWidget > QWidget {
    background: transparent;
}

QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 0;
}

QScrollBar::handle:vertical {
    background: #C5CDD8;
    border-radius: 5px;
    min-height: 30px;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}

QWidget#sectionFrame {
    background: transparent;
    border: none;
}

QLabel#sectionTitle {
    background: transparent;
    border: none;
    color: #3D4A5C;
    font-size: 12px;
    font-weight: 600;
}

QStatusBar {
    background: #FFFFFF;
    border-top: 1px solid #D5DCE5;
    color: #6B7A8A;
}

QToolTip {
    background-color: #FFFFFF;
    color: #1B2430;
    border: 1px solid #C5CDD8;
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 12px;
}

QDialogButtonBox QPushButton {
    border-radius: 8px;
    min-width: 80px;
}
"""

# Compat pour imports existants
APP_STYLESHEET = DARK_STYLESHEET

_current_theme: str = "dark"


def current_theme() -> str:
    return _current_theme


def system_is_dark() -> bool:
    """Détecte le thème clair/sombre Windows via Qt."""
    app = QGuiApplication.instance()
    if app is not None:
        hints = app.styleHints()
        scheme = hints.colorScheme()
        if scheme == Qt.ColorScheme.Light:
            return False
        if scheme == Qt.ColorScheme.Dark:
            return True
    # Fallback registre Windows
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(value) == 0
    except OSError:
        return True


def resolve_theme(preference: str | None) -> str:
    """Retourne 'dark' ou 'light' selon la préférence."""
    pref = (preference or "system").strip().lower()
    if pref in ("dark", "light"):
        return pref
    return "dark" if system_is_dark() else "light"


def apply_theme(app: QApplication | None = None, preference: str | None = "system") -> str:
    """Applique le QSS résolu. Retourne 'dark' ou 'light'."""
    global _current_theme
    resolved = resolve_theme(preference)
    _current_theme = resolved
    target = app or QApplication.instance()
    if target is not None:
        base = DARK_STYLESHEET if resolved == "dark" else LIGHT_STYLESHEET
        target.setStyleSheet(_with_control_icon_urls(base, resolved))
    return resolved
