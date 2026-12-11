"""Interrupteur (toggle) style switch à la place d'une case à cocher."""

from __future__ import annotations

from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, QRectF, Qt, QSize
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QLabel, QSizePolicy, QWidget


class Switch(QAbstractButton):
    """Toggle compact inspiré des interrupteurs Windows / mobile."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._offset = 0.0
        self._anim = QPropertyAnimation(self, b"offset", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(44, 24)

    def _get_offset(self) -> float:
        return self._offset

    def _set_offset(self, value: float) -> None:
        self._offset = value
        self.update()

    offset = Property(float, _get_offset, _set_offset)

    def _animate(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._offset)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def showEvent(self, event) -> None:  # noqa: N802
        self._offset = 1.0 if self.isChecked() else 0.0
        super().showEvent(event)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        track = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        radius = track.height() / 2.0

        if self.isEnabled():
            track_on = QColor("#2F6FED")
            track_off = QColor("#3D4A5C") if self._is_dark() else QColor("#C5CDD8")
        else:
            track_on = QColor("#3A4F7A")
            track_off = QColor("#2A3340") if self._is_dark() else QColor("#D8DEE6")

        t = self._offset
        color = QColor(
            int(track_off.red() + (track_on.red() - track_off.red()) * t),
            int(track_off.green() + (track_on.green() - track_off.green()) * t),
            int(track_off.blue() + (track_on.blue() - track_off.blue()) * t),
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        path = QPainterPath()
        path.addRoundedRect(track, radius, radius)
        painter.drawPath(path)

        margin = 2.5
        knob_d = track.height() - margin * 2
        travel = track.width() - knob_d - margin * 2
        knob_x = track.x() + margin + travel * t
        knob_y = track.y() + margin
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QRectF(knob_x, knob_y, knob_d, knob_d))

    def _is_dark(self) -> bool:
        from ui.styles import current_theme

        return current_theme() != "light"


class SwitchRow(QWidget):
    """Ligne libellé + interrupteur, alignée pour les formulaires."""

    def __init__(self, text: str = "", parent=None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(12)

        self.label = QLabel(text, self)
        self.label.setWordWrap(True)
        self.label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.label, 1)

        self.switch = Switch(self)
        layout.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignVCenter)

    def isChecked(self) -> bool:  # noqa: N802
        return self.switch.isChecked()

    def setChecked(self, checked: bool) -> None:  # noqa: N802
        self.switch.setChecked(checked)

    def setEnabled(self, enabled: bool) -> None:  # noqa: N802
        super().setEnabled(enabled)
        self.label.setEnabled(enabled)
        self.switch.setEnabled(enabled)

    def setText(self, text: str) -> None:  # noqa: N802
        self.label.setText(text)

    def setToolTip(self, tip: str) -> None:  # noqa: N802
        super().setToolTip(tip)
        self.label.setToolTip(tip)
        self.switch.setToolTip(tip)

    def toggled(self):
        return self.switch.toggled
