"""Header back button and network chip."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QPushButton, QWidget

from ui.fonts import UI_FAMILY
from ui.widgets.glass import GlassPopup

_PRIMARY = QColor("#3E88F7")
_CHIP_BG = QColor("#12161D")
_CHIP_BORDER = QColor("#1D222B")
_CHIP_TEXT = QColor("#E0E2EA")
_CHIP_PAD = 10
_CHIP_GAP = 4
_CHIP_DOT = 8


class BackButton(QPushButton):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("navButton")
        self.setCursor(Qt.PointingHandCursor)
        self.setFlat(True)
        self.setFixedHeight(32)
        self.setMinimumWidth(78)
        self._hover = False

    def sizeHint(self) -> QSize:
        return QSize(78, 32)

    def enterEvent(self, event) -> None:
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if self._hover:
            path = QPainterPath()
            path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
            painter.fillPath(path, QColor("#12161D"))
        color = _PRIMARY
        pen = QPen(color)
        pen.setWidthF(1.6)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        mid_y = self.height() / 2
        painter.drawLine(10, int(mid_y), 20, int(mid_y))
        painter.drawLine(10, int(mid_y), 15, int(mid_y - 5))
        painter.drawLine(10, int(mid_y), 15, int(mid_y + 5))
        painter.setPen(color)
        font = QFont(UI_FAMILY)
        font.setPixelSize(14)
        font.setWeight(QFont.DemiBold)
        painter.setFont(font)
        painter.drawText(QRectF(26, 0, self.width() - 30, self.height()), Qt.AlignVCenter | Qt.AlignLeft, "Back")


class NetChip(QPushButton):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("netStatus")
        self.setCursor(Qt.PointingHandCursor)
        self.setFlat(True)
        self.setFocusPolicy(Qt.NoFocus)
        font = QFont(UI_FAMILY)
        font.setPixelSize(12)
        font.setWeight(QFont.DemiBold)
        self._text_width = QFontMetrics(font).horizontalAdvance("net")
        width = _CHIP_PAD + self._text_width + _CHIP_GAP + _CHIP_DOT + _CHIP_PAD
        self.setFixedSize(width, 28)
        self._color = QColor("#30CF30")

    def set_color(self, color: str) -> None:
        self._color = QColor(color)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 14, 14)
        painter.fillPath(path, _CHIP_BG)
        painter.setPen(QPen(_CHIP_BORDER, 1))
        painter.drawPath(path)
        painter.setPen(_CHIP_TEXT)
        font = QFont(UI_FAMILY)
        font.setPixelSize(12)
        font.setWeight(QFont.DemiBold)
        painter.setFont(font)
        painter.drawText(
            QRectF(_CHIP_PAD, 0, self._text_width + 2, self.height()),
            Qt.AlignVCenter | Qt.AlignLeft,
            "net",
        )
        painter.setPen(Qt.NoPen)
        painter.setBrush(self._color)

        mid = self.height() / 2
        painter.drawEllipse(
            QRectF(
                _CHIP_PAD + self._text_width + _CHIP_GAP,
                mid - _CHIP_DOT / 2 + 1,
                _CHIP_DOT,
                _CHIP_DOT,
            )
        )


class NetPopup(GlassPopup):
    """Placeholder popup under the network chip."""

    def __init__(self, window) -> None:
        super().__init__(window, "coinMenu")
        self.window = window
        self.setFixedSize(220, 88)

    def open_under(self, chip: QWidget) -> None:
        origin = chip.mapToGlobal(QPoint(chip.width() - self.width(), chip.height() + 6))
        left = self.window.mapToGlobal(QPoint(8, 0)).x()
        right = self.window.mapToGlobal(QPoint(self.window.width() - 8, 0)).x()
        origin.setX(max(left, min(origin.x(), right - self.width())))
        self.prepare_glass(self.window, origin)
        self.move(origin)
        self.show()
