"""Small self-painted toolbar buttons for the added features."""

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QPainter, QPalette, QPen
from PyQt6.QtWidgets import QSizePolicy, QStyle, QStyleOptionButton

from feeluown.gui.widgets.selfpaint_btn import SelfPaintAbstractSquareButton


class _FeatureButton(SelfPaintAbstractSquareButton):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def _ink(self):
        color = self.palette().color(QPalette.ColorRole.WindowText)
        return color

    def _paint_background(self, painter):
        self.paint_round_bg_when_hover(painter)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        if option.state & QStyle.StateFlag.State_HasFocus:
            color = self.palette().color(QPalette.ColorRole.HighlightedText)
            painter.save()
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(color, 1.5))
            painter.drawEllipse(self.rect().adjusted(2, 2, -2, -2))
            painter.restore()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.update()


class TimerButton(_FeatureButton):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._active = False

    def set_active(self, active: bool):
        if active != self._active:
            self._active = active
            self.update()

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_background(painter)
        ink = self._ink()
        pen = QPen(ink)
        pen.setWidthF(1.5)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        side = self.width() * 0.48
        rect = QRectF(
            (self.width() - side) / 2,
            (self.height() - side) / 2,
            side,
            side,
        )
        painter.drawEllipse(rect)
        center = rect.center()
        painter.drawLine(center, QPointF(center.x(), center.y() - side * 0.27))
        painter.drawLine(
            center,
            QPointF(center.x() + side * 0.20, center.y() + side * 0.12),
        )
        if self._active:
            badge = QRectF(
                self.width() - self.width() * 0.32,
                self.height() * 0.14,
                self.width() * 0.18,
                self.width() * 0.18,
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self.palette().color(QPalette.ColorRole.HighlightedText))
            painter.drawEllipse(badge)


class ThemeButton(_FeatureButton):
    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_background(painter)
        ink = self._ink()
        side = self.width() * 0.50
        rect = QRectF(
            (self.width() - side) / 2,
            (self.height() - side) / 2,
            side,
            side,
        )
        painter.setPen(QPen(ink, 1.4))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(rect)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ink)
        painter.drawChord(rect, 90 * 16, 180 * 16)


class MicrophoneButton(_FeatureButton):
    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_background(painter)
        ink = self._ink()
        pen = QPen(ink)
        pen.setWidthF(1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        cx = self.width() / 2
        cy = self.height() / 2
        capsule = QRectF(cx - 3.0, cy - 10.0, 6.0, 12.0)
        painter.drawRoundedRect(capsule, 3.0, 3.0)
        arc = QRectF(cx - 7.0, cy - 5.0, 14.0, 12.0)
        painter.drawArc(arc, 180 * 16, 180 * 16)
        painter.drawLine(QPointF(cx, cy + 7.0), QPointF(cx, cy + 10.0))
        painter.drawLine(QPointF(cx - 4.0, cy + 10.0), QPointF(cx + 4.0, cy + 10.0))
