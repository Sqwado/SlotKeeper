"""Feuilles de style QSS — thèmes sombre / clair + suivi système."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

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

QComboBox::drop-down {
    border: none;
    width: 24px;
    border-top-right-radius: 8px;
    border-bottom-right-radius: 8px;
}

QComboBox QAbstractItemView {
    background-color: #1A1F27;
    border: 1px solid #2A3340;
    border-radius: 8px;
    selection-background-color: #2F6FED;
    outline: 0;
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

QGroupBox {
    background-color: #1A1F27;
    border: 1px solid #2A3340;
    border-radius: 12px;
    margin-top: 12px;
    padding: 14px 12px 12px 12px;
    font-weight: 600;
}

QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    color: #9AA7B5;
    background: transparent;
}

QStatusBar {
    background: #0F1318;
    border-top: 1px solid #2A3340;
    color: #8B97A6;
}

QToolTip {
    background-color: #1A1F27;
    color: #E8ECF1;
    border: 1px solid #2A3340;
    border-radius: 6px;
    padding: 4px 8px;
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

QComboBox::drop-down {
    border: none;
    width: 24px;
    border-top-right-radius: 8px;
    border-bottom-right-radius: 8px;
}

QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    border: 1px solid #C5CDD8;
    border-radius: 8px;
    selection-background-color: #2F6FED;
    selection-color: #FFFFFF;
    outline: 0;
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

QGroupBox {
    background-color: #FFFFFF;
    border: 1px solid #D5DCE5;
    border-radius: 12px;
    margin-top: 12px;
    padding: 14px 12px 12px 12px;
    font-weight: 600;
    color: #1B2430;
}

QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    color: #5C6B7A;
    background: transparent;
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
    border-radius: 6px;
    padding: 4px 8px;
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
        target.setStyleSheet(DARK_STYLESHEET if resolved == "dark" else LIGHT_STYLESHEET)
    return resolved
