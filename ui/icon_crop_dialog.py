"""Modal de cadrage d'icône : zoom + drag + aperçu coins arrondis."""

from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ui.game_icons import _CORNER_RADIUS, display_size


_PREVIEW_SIZE = 220
_EXPORT_SIZE = 256


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def crop_icon_pixmap(
    source: QPixmap,
    *,
    out_size: int,
    zoom: float,
    offset_x: float,
    offset_y: float,
    radius: int,
) -> QPixmap:
    """Zoom (≥1) + offset, crop carré, coins arrondis."""
    if source.isNull() or out_size <= 0:
        return QPixmap()

    zoom = max(1.0, float(zoom))
    base = max(out_size / max(1, source.width()), out_size / max(1, source.height()))
    scale = base * zoom
    scaled_w = max(out_size, int(round(source.width() * scale)))
    scaled_h = max(out_size, int(round(source.height() * scale)))
    scaled = source.scaled(
        scaled_w,
        scaled_h,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )

    max_x = max(0, scaled.width() - out_size)
    max_y = max(0, scaled.height() - out_size)
    origin_x = (max_x / 2) + offset_x
    origin_y = (max_y / 2) + offset_y
    origin_x = _clamp(origin_x, 0, max_x)
    origin_y = _clamp(origin_y, 0, max_y)

    cropped = scaled.copy(int(origin_x), int(origin_y), out_size, out_size)
    out = QPixmap(out_size, out_size)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(0, 0, out_size, out_size, radius, radius)
    painter.setClipPath(path)
    painter.drawPixmap(0, 0, cropped)
    painter.end()
    return out


class _CropPreview(QWidget):
    """Zone d'aperçu : drag pour déplacer le cadrage."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(_PREVIEW_SIZE + 24, _PREVIEW_SIZE + 24)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._pixmap = QPixmap()
        self._dragging = False
        self._last_pos = QPoint()
        self.on_pan = None  # callable(dx, dy)

    def set_preview(self, pixmap: QPixmap) -> None:
        self._pixmap = pixmap
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Damier pour voir la transparence des coins
        cell = 10
        for y in range(0, self.height(), cell):
            for x in range(0, self.width(), cell):
                color = QColor("#2A3340") if ((x // cell) + (y // cell)) % 2 == 0 else QColor("#1A1F27")
                painter.fillRect(x, y, cell, cell, color)

        if self._pixmap.isNull():
            return
        x = (self.width() - self._pixmap.width()) // 2
        y = (self.height() - self._pixmap.height()) // 2
        painter.drawPixmap(x, y, self._pixmap)

        # Contour arrondi
        margin_x = x
        margin_y = y
        path = QPainterPath()
        path.addRoundedRect(
            margin_x,
            margin_y,
            self._pixmap.width(),
            self._pixmap.height(),
            _CORNER_RADIUS,
            _CORNER_RADIUS,
        )
        painter.setPen(QColor("#2F6FED"))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._last_pos = event.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if not self._dragging or self.on_pan is None:
            return
        pos = event.position().toPoint()
        delta = pos - self._last_pos
        self._last_pos = pos
        self.on_pan(delta.x(), delta.y())

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self.setCursor(Qt.CursorShape.OpenHandCursor)


class IconCropDialog(QDialog):
    """Choisit le zoom / cadrage avant d'enregistrer l'icône."""

    def __init__(self, image_path: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Cadrer l'icône")
        self.setMinimumWidth(360)
        self._source = QPixmap(image_path)
        self._zoom = 1.0
        self._offset_x = 0.0
        self._offset_y = 0.0
        self._result_path = ""

        root = QVBoxLayout(self)
        root.setSpacing(12)

        hint = QLabel(
            "Ajuste le zoom, puis glisse l'image pour cadrer. "
            "L'aperçu montre le résultat avec coins arrondis."
        )
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.preview = _CropPreview()
        self.preview.on_pan = self._on_pan
        preview_row = QHBoxLayout()
        preview_row.addStretch(1)
        preview_row.addWidget(self.preview)
        preview_row.addStretch(1)
        root.addLayout(preview_row)

        zoom_row = QHBoxLayout()
        self.zoom_label = QLabel("Zoom 100 %")
        self.zoom_label.setMinimumWidth(100)
        zoom_row.addWidget(self.zoom_label)
        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setRange(100, 300)
        self.zoom_slider.setValue(100)
        self.zoom_slider.setSingleStep(5)
        self.zoom_slider.setPageStep(25)
        self.zoom_slider.valueChanged.connect(self._on_zoom_changed)
        zoom_row.addWidget(self.zoom_slider, 1)
        root.addLayout(zoom_row)

        tiny = QLabel()
        tiny.setFixedSize(display_size(), display_size())
        tiny.setObjectName("gameIcon")
        tiny.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tiny_preview = tiny
        tiny_row = QHBoxLayout()
        tiny_caption = QLabel("Taille liste")
        tiny_caption.setObjectName("mutedLabel")
        tiny_row.addWidget(tiny_caption)
        tiny_row.addWidget(self.tiny_preview)
        tiny_row.addStretch(1)
        root.addLayout(tiny_row)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept_crop)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        if self._source.isNull():
            hint.setText("Impossible de charger cette image.")
            buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)
        else:
            self._refresh_preview()

    def result_path(self) -> str:
        return self._result_path

    def _on_zoom_changed(self, value: int) -> None:
        self._zoom = value / 100.0
        self.zoom_label.setText(f"Zoom {value} %")
        # Recentrer un peu les offsets pour rester dans les limites
        self._clamp_offsets()
        self._refresh_preview()

    def _on_pan(self, dx: int, dy: int) -> None:
        # Inverser le drag : tirer l'image vers la droite = voir la partie gauche
        scale = _EXPORT_SIZE / _PREVIEW_SIZE
        self._offset_x -= dx * scale
        self._offset_y -= dy * scale
        self._clamp_offsets()
        self._refresh_preview()

    def _clamp_offsets(self) -> None:
        if self._source.isNull():
            return
        base = max(
            _EXPORT_SIZE / max(1, self._source.width()),
            _EXPORT_SIZE / max(1, self._source.height()),
        )
        scale = base * max(1.0, self._zoom)
        scaled_w = max(_EXPORT_SIZE, int(round(self._source.width() * scale)))
        scaled_h = max(_EXPORT_SIZE, int(round(self._source.height() * scale)))
        max_x = max(0, scaled_w - _EXPORT_SIZE)
        max_y = max(0, scaled_h - _EXPORT_SIZE)
        # offset est relatif au centre
        self._offset_x = _clamp(self._offset_x, -max_x / 2, max_x / 2)
        self._offset_y = _clamp(self._offset_y, -max_y / 2, max_y / 2)

    def _render(self, size: int) -> QPixmap:
        radius = max(8, int(round(_CORNER_RADIUS * (size / display_size()))))
        return crop_icon_pixmap(
            self._source,
            out_size=size,
            zoom=self._zoom,
            offset_x=self._offset_x * (size / _EXPORT_SIZE),
            offset_y=self._offset_y * (size / _EXPORT_SIZE),
            radius=radius,
        )

    def _refresh_preview(self) -> None:
        large = self._render(_PREVIEW_SIZE)
        self.preview.set_preview(large)
        self.tiny_preview.setPixmap(self._render(display_size()))

    def _accept_crop(self) -> None:
        if self._source.isNull():
            self.reject()
            return
        exported = self._render(_EXPORT_SIZE)
        tmp = tempfile.NamedTemporaryFile(prefix="slotkeeper_icon_", suffix=".png", delete=False)
        tmp_path = Path(tmp.name)
        tmp.close()
        if not exported.save(str(tmp_path), "PNG"):
            self.reject()
            return
        self._result_path = str(tmp_path)
        self.accept()
