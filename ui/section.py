"""Section style onglet navigateur : une seule surface liée au titre."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QRectF, Qt, QSize
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


class SectionFrame(QWidget):
    """
    Zone de contenu + titre en excroissance type onglet Chrome :
    même fill, coins hauts arrondis, raccords concaves vers le corps.
    """

    _TAB_H = 26
    _TAB_PAD_X = 14
    _TAB_LEFT = 28  # ≥ corner + fillet pour éviter un angle croisé
    _CORNER = 12.0
    _FILLET = 10.0
    _TAB_TOP_R = 10.0

    def __init__(self, title: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("sectionFrame")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

        self._title = QLabel(title, self)
        self._title.setObjectName("sectionTitle")
        self._title.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self._title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title.setFixedHeight(self._TAB_H)

        self._body = QVBoxLayout(self)
        self._body.setContentsMargins(14, self._TAB_H + 10, 14, 12)
        self._body.setSpacing(10)

        self._title.raise_()

    def setTitle(self, title: str) -> None:  # noqa: N802
        self._title.setText(title)
        self._reposition_title()
        self.update()

    def title(self) -> str:
        return self._title.text()

    def body_layout(self) -> QVBoxLayout:
        return self._body

    def addWidget(self, widget: QWidget) -> None:  # noqa: N802
        self._body.addWidget(widget)

    def addLayout(self, layout) -> None:  # noqa: N802
        self._body.addLayout(layout)

    def sizeHint(self) -> QSize:  # noqa: N802
        hint = super().sizeHint()
        return QSize(hint.width(), max(hint.height(), self._TAB_H + 40))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._reposition_title()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._reposition_title()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() in (QEvent.Type.StyleChange, QEvent.Type.FontChange, QEvent.Type.PaletteChange):
            self._reposition_title()
            self.update()

    def _tab_width(self) -> float:
        fm = self._title.fontMetrics()
        text_w = fm.horizontalAdvance(self._title.text())
        return float(text_w + self._TAB_PAD_X * 2)

    def _reposition_title(self) -> None:
        tw = int(self._tab_width())
        self._title.setGeometry(self._TAB_LEFT, 0, tw, self._TAB_H)
        self._title.raise_()

    def _colors(self) -> tuple[QColor, QColor]:
        from ui.styles import current_theme

        if current_theme() == "light":
            return QColor("#FFFFFF"), QColor("#D5DCE5")
        return QColor("#1A1F27"), QColor("#2A3340")

    def _shape(self, inset: float = 0.0) -> QPainterPath:
        """Forme onglet + corps. inset décale vers l'intérieur pour le trait."""
        w = float(self.width()) - inset
        h = float(self.height()) - inset
        x0 = inset
        y0 = inset
        tab_h = float(self._TAB_H)
        tab_x = float(self._TAB_LEFT)
        tab_w = self._tab_width()
        r = max(1.0, self._CORNER - inset * 0.25)
        tr = max(1.0, self._TAB_TOP_R - inset * 0.25)
        f = max(1.0, self._FILLET)

        tab_w = min(tab_w, max(40.0, w - tab_x - f - r - 8))
        tab_right = tab_x + tab_w
        body_top = tab_h

        path = QPainterPath()
        # Bord haut du corps → raccord concave gauche (Bézier type Chrome)
        path.moveTo(x0 + r, body_top)
        path.lineTo(tab_x - f, body_top)
        path.cubicTo(
            tab_x - f * 0.35, body_top,
            tab_x, body_top - f * 0.35,
            tab_x, body_top - f,
        )

        path.lineTo(tab_x, tr)
        path.arcTo(QRectF(tab_x, y0, 2 * tr, 2 * tr), 180, -90)
        path.lineTo(tab_right - tr, y0)
        path.arcTo(QRectF(tab_right - 2 * tr, y0, 2 * tr, 2 * tr), 90, -90)

        # Raccord concave droit
        path.lineTo(tab_right, body_top - f)
        path.cubicTo(
            tab_right, body_top - f * 0.35,
            tab_right + f * 0.35, body_top,
            tab_right + f, body_top,
        )

        path.lineTo(w - r, body_top)
        path.arcTo(QRectF(w - 2 * r, body_top, 2 * r, 2 * r), 90, -90)
        path.lineTo(w, h - r)
        path.arcTo(QRectF(w - 2 * r, h - 2 * r, 2 * r, 2 * r), 0, -90)
        path.lineTo(x0 + r, h)
        path.arcTo(QRectF(x0, h - 2 * r, 2 * r, 2 * r), 270, -90)
        path.lineTo(x0, body_top + r)
        path.arcTo(QRectF(x0, body_top, 2 * r, 2 * r), 180, -90)
        path.closeSubpath()
        return path

    def paintEvent(self, event) -> None:  # noqa: N802
        del event
        fill, border = self._colors()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        shape = self._shape(0.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawPath(shape)

        pen = QPen(border, 1.0)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(shape)
        painter.end()
