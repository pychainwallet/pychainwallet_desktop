"""Price chart and loading shimmer."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget


class ShimmerBox(QWidget):
    def __init__(self, height: int = 180, width: int | None = None, radius: int = 12) -> None:
        super().__init__()
        self._radius = radius
        if width is None:
            self.setFixedHeight(height)
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        else:
            self.setFixedSize(width, height)
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def showEvent(self, event) -> None:
        self._timer.start(30)
        super().showEvent(event)

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def _tick(self) -> None:
        self._phase = (self._phase + 0.02) % 1.4
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, self._radius, self._radius)
        painter.fillPath(path, QColor("#1c1c1d"))
        shine = QLinearGradient(rect.left() + rect.width() * (self._phase - 0.4), 0,
                                rect.left() + rect.width() * self._phase, 0)
        shine.setColorAt(0.0, QColor(255, 255, 255, 0))
        shine.setColorAt(0.5, QColor(255, 255, 255, 28))
        shine.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillPath(path, shine)


class PriceChart(QWidget):
    """Price line. set_points takes (timestamp, price string)."""

    scrubbed = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(180)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMouseTracking(True)
        self.setCursor(Qt.CrossCursor)
        self._points: list[tuple[int, float]] = []
        self._hover: int | None = None

    def set_points(self, points: list[tuple[int, str]]) -> None:
        ready: list[tuple[int, float]] = []
        for stamp, price in points:
            try:
                ready.append((int(stamp), float(price)))
            except (TypeError, ValueError):
                continue
        self._points = ready
        if self._hover is not None and self._hover >= len(self._points):
            self._hover = None
            self.scrubbed.emit(None)
        self.update()

    def first_price(self) -> float | None:
        if not self._points:
            return None
        return self._points[0][1]

    def hover_date(self) -> str:
        """Hover date, or empty if not scrubbing."""
        if self._hover is None:
            return ""
        return _stamp_text(self._points[self._hover][0], self._points)

    def mouseMoveEvent(self, event) -> None:
        self._scrub_at(event.position().x())
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._scrub_at(event.position().x())
        super().mousePressEvent(event)

    def leaveEvent(self, event) -> None:
        self._clear_scrub()
        super().leaveEvent(event)

    def hideEvent(self, event) -> None:
        self._clear_scrub()
        super().hideEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if len(self._points) < 2:
            return
        left, top, right, bottom = self._box()
        values = [price for _stamp, price in self._points]
        low = min(values)
        high = max(values)
        span = high - low or 1.0
        width = max(1, right - left)
        height = max(1, bottom - top)
        path = QPainterPath()
        fill = QPainterPath()
        coords: list[tuple[float, float]] = []
        for index, value in enumerate(values):
            x = left + width * index / (len(values) - 1)
            y = bottom - height * (value - low) / span
            coords.append((x, y))
            if index == 0:
                path.moveTo(x, y)
                fill.moveTo(x, bottom)
                fill.lineTo(x, y)
            else:
                path.lineTo(x, y)
                fill.lineTo(x, y)
        fill.lineTo(right, bottom)
        fill.closeSubpath()
        rising = values[-1] >= values[0]
        color = QColor("#30CF30") if rising else QColor("#EB5545")
        shade = QColor(color)
        shade.setAlpha(40)
        painter.fillPath(fill, shade)
        painter.setPen(QPen(color, 2))
        painter.drawPath(path)
        if self._hover is None:
            return
        x, y = coords[self._hover]
        painter.setPen(QPen(QColor("#e0e2ea"), 1, Qt.DashLine))
        painter.drawLine(int(x), top, int(x), bottom)
        painter.setBrush(color)
        painter.setPen(QPen(QColor("#e0e2ea"), 2))
        painter.drawEllipse(QRectF(x - 4, y - 4, 8, 8))

    def _box(self) -> tuple[int, int, int, int]:
        return 8, 12, self.width() - 8, self.height() - 12

    def _scrub_at(self, x: float) -> None:
        if len(self._points) < 2:
            return
        left, _top, right, _bottom = self._box()
        width = max(1, right - left)
        ratio = (x - left) / width
        index = round(ratio * (len(self._points) - 1))
        index = max(0, min(len(self._points) - 1, index))
        if index == self._hover:
            return
        self._hover = index
        stamp, price = self._points[index]
        self.scrubbed.emit((stamp, price))
        self.update()

    def _clear_scrub(self) -> None:
        if self._hover is None:
            return
        self._hover = None
        self.scrubbed.emit(None)
        self.update()


def _stamp_text(stamp: int, points: list[tuple[int, float]]) -> str:
    moment = datetime.fromtimestamp(stamp / 1000)
    if len(points) >= 2 and abs(points[1][0] - points[0][0]) >= 20 * 60 * 60 * 1000:
        return moment.strftime("%d.%m.%Y")
    return moment.strftime("%d.%m.%Y %H:%M")
