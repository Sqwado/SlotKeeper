"""Icônes de jeux : image custom, .exe Windows, sidecar, fallback initiales."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QFileInfo, QSize, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QFileIconProvider

_ICON_CACHE: dict[str, QIcon] = {}
_PROVIDER: QFileIconProvider | None = None
_ICON_SIZE = 64
_CORNER_RADIUS = 12
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".ico", ".gif"}


def _provider() -> QFileIconProvider:
    global _PROVIDER
    if _PROVIDER is None:
        _PROVIDER = QFileIconProvider()
    return _PROVIDER


def clear_icon_cache() -> None:
    _ICON_CACHE.clear()


def display_size() -> int:
    return _ICON_SIZE


def _device_pixel_ratio() -> float:
    screen = QGuiApplication.primaryScreen()
    if screen is None:
        return 1.0
    return float(screen.devicePixelRatio() or 1.0)


def round_pixmap(source: QPixmap, size: int = _ICON_SIZE, radius: int = _CORNER_RADIUS) -> QPixmap:
    """Recadre / scale + coins arrondis (pixels physiques)."""
    if source.isNull():
        return source
    scaled = source.scaled(
        size,
        size,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    x = max(0, (scaled.width() - size) // 2)
    y = max(0, (scaled.height() - size) // 2)
    cropped = scaled.copy(x, y, size, size)

    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(0, 0, size, size, radius, radius)
    painter.setClipPath(path)
    painter.drawPixmap(0, 0, cropped)
    painter.end()
    return out


def pixmap_for_label(icon: QIcon, logical_size: int = _ICON_SIZE) -> QPixmap:
    """Pixmap HiDPI-ready pour QLabel (évite les icônes minuscules sur écrans scalés)."""
    dpr = _device_pixel_ratio()
    phys = max(logical_size, int(round(logical_size * dpr)))
    # Demande une grande taille à QIcon, puis arrondit
    raw = icon.pixmap(QSize(phys * 2, phys * 2))
    if raw.isNull():
        raw = icon.pixmap(phys, phys)
    if raw.isNull():
        return raw
    rounded = round_pixmap(raw, size=phys, radius=max(8, int(round(_CORNER_RADIUS * dpr))))
    rounded.setDevicePixelRatio(dpr)
    return rounded


def _letter_icon(title: str, size: int = _ICON_SIZE) -> QIcon:
    letter = ""
    for ch in (title or "").strip():
        if ch.isalnum():
            letter = ch.upper()
            break
    if not letter:
        letter = "?"

    dpr = _device_pixel_ratio()
    phys = max(size, int(round(size * dpr)))
    pixmap = QPixmap(phys, phys)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    radius = max(8, int(round(_CORNER_RADIUS * dpr)))
    painter.setBrush(QColor("#2A3545"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(0, 0, phys, phys, radius, radius)
    painter.setPen(QColor("#D7DEE8"))
    font = QFont()
    font.setPixelSize(max(18, phys // 2))
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, letter)
    painter.end()
    pixmap.setDevicePixelRatio(dpr)
    return QIcon(pixmap)


def _load_image_file(path: Path, size: int) -> QIcon | None:
    if not path.is_file() or path.suffix.lower() not in _IMAGE_SUFFIXES:
        return None
    pixmap = QPixmap(str(path))
    if pixmap.isNull():
        return None
    dpr = _device_pixel_ratio()
    phys = max(size, int(round(size * dpr)))
    rounded = round_pixmap(pixmap, size=phys, radius=max(8, int(round(_CORNER_RADIUS * dpr))))
    rounded.setDevicePixelRatio(dpr)
    return QIcon(rounded)


def _load_exe_icon(path: Path, size: int) -> QIcon | None:
    if not path.is_file() or path.suffix.lower() not in {".exe", ".lnk"}:
        return None
    try:
        file_icon = _provider().icon(QFileInfo(str(path)))
        if file_icon.isNull():
            return None
        dpr = _device_pixel_ratio()
        phys = max(size, int(round(size * dpr)))
        # Demande large pour éviter l'icône 16×16 Windows
        pixmap = file_icon.pixmap(QSize(max(256, phys * 2), max(256, phys * 2)))
        if pixmap.isNull() or pixmap.width() < 24:
            pixmap = file_icon.pixmap(QSize(phys * 2, phys * 2))
        if pixmap.isNull():
            return None
        rounded = round_pixmap(pixmap, size=phys, radius=max(8, int(round(_CORNER_RADIUS * dpr))))
        rounded.setDevicePixelRatio(dpr)
        return QIcon(rounded)
    except Exception:
        return None


def _sidecar_candidates(exe: Path) -> list[Path]:
    folder = exe.parent
    stem = exe.stem
    names = [
        "icon.png",
        "icon.ico",
        "logo.png",
        "logo.ico",
        "game.png",
        "cover.png",
        f"{stem}.png",
        f"{stem}.ico",
        f"{stem}.jpg",
    ]
    return [folder / name for name in names]


def _exe_candidates(exe_path: str, extra_exe_paths: list[str] | None) -> list[Path]:
    candidates: list[Path] = []
    if exe_path:
        candidates.append(Path(exe_path))
    for raw in extra_exe_paths or []:
        if raw:
            candidates.append(Path(raw))
    return candidates


def _icon_from_exes(exe_candidates: list[Path], size: int) -> QIcon | None:
    for exe in exe_candidates:
        for side in _sidecar_candidates(exe):
            icon = _load_image_file(side, size)
            if icon is not None:
                return icon
        icon = _load_exe_icon(exe, size)
        if icon is not None:
            return icon
    return None


def icon_for_game(
    *,
    title: str,
    exe_path: str = "",
    icon_path: str = "",
    extra_exe_paths: list[str] | None = None,
    size: int = _ICON_SIZE,
) -> QIcon:
    """Custom image > sidecar près de l'exe > icône .exe > initiale."""
    key = f"{icon_path}|{exe_path}|{','.join(extra_exe_paths or [])}|{title}|{size}".lower()
    cached = _ICON_CACHE.get(key)
    if cached is not None and not cached.isNull():
        return cached

    icon: QIcon | None = None
    if icon_path:
        icon = _load_image_file(Path(icon_path), size)
    if icon is None:
        icon = _icon_from_exes(_exe_candidates(exe_path, extra_exe_paths), size)
    if icon is None:
        icon = _letter_icon(title, size=size)

    _ICON_CACHE[key] = icon
    return icon
