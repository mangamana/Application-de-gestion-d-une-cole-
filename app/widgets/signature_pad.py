"""Zone de signature à la souris, au stylet ou au doigt (écran tactile).

Sous Windows, le tactile et le stylet sont convertis en événements souris par Qt ;
la zone fonctionne donc avec tous les périphériques de pointage.
"""

from __future__ import annotations

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from app.config import theme

INK = QColor("#0B1F4D")
PAPER = "#FFFFFF"
PAPER_HINT = "#64748B"


class SignaturePad(QWidget):
    changed = Signal()

    def __init__(self, parent: QWidget | None = None, pen_width: float = 2.6) -> None:
        super().__init__(parent)
        self._strokes: list[list[QPointF]] = []
        self._pen_width = pen_width
        self.setMinimumSize(320, 130)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_StaticContents)
        self.setToolTip("Signez dans ce cadre avec la souris, le stylet ou le doigt.")

    # ------------------------------------------------------------ état
    def is_empty(self) -> bool:
        return not any(self._strokes)

    def clear(self) -> None:
        self._strokes.clear()
        self.update()
        self.changed.emit()

    def add_stroke(self, points: list[tuple[float, float]]) -> None:
        """Ajoute un tracé (coordonnées du widget) — utile pour les tests."""
        self._strokes.append([QPointF(x, y) for x, y in points])
        self.update()
        self.changed.emit()

    # ------------------------------------------------------------ souris / stylet
    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._strokes.append([event.position()])
            self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.buttons() & Qt.MouseButton.LeftButton and self._strokes:
            point = event.position()
            if self.rect().contains(point.toPoint()):
                self._strokes[-1].append(point)
                self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.changed.emit()

    # ------------------------------------------------------------ dessin
    def _path(self, scale: float = 1.0) -> QPainterPath:
        path = QPainterPath()
        for stroke in self._strokes:
            if not stroke:
                continue
            path.moveTo(stroke[0] * scale)
            if len(stroke) == 1:  # simple point
                path.lineTo(stroke[0] * scale + QPointF(0.5, 0.5))
            for point in stroke[1:]:
                path.lineTo(point * scale)
        return path

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        # Le cadre reste une « feuille » blanche, quel que soit le thème.
        painter.setPen(QPen(QColor(theme.BORDER), 1))
        painter.setBrush(QColor(PAPER))
        painter.drawRoundedRect(rect, 8, 8)

        baseline_y = self.height() - 28
        painter.setPen(QPen(QColor("#CBD5E1"), 1, Qt.PenStyle.DashLine))
        painter.drawLine(20, baseline_y, self.width() - 20, baseline_y)
        if self.is_empty():
            painter.setPen(QColor(PAPER_HINT))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Signez ici")

        painter.setPen(QPen(INK, self._pen_width, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(self._path())
        painter.end()

    # ------------------------------------------------------------ export
    def to_png_bytes(self, scale: float = 2.0) -> bytes | None:
        """Signature en PNG (fond transparent), ou None si la zone est vide."""
        if self.is_empty():
            return None
        width, height = max(self.width(), 1), max(self.height(), 1)
        image = QImage(int(width * scale), int(height * scale), QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(INK, self._pen_width * scale, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(self._path(scale))
        painter.end()

        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "PNG")
        buffer.close()
        return bytes(data.data())
