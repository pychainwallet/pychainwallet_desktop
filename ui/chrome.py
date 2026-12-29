"""Custom title bar."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from ui.style import WINDOW_RADIUS


def clip_to_window(painter: QPainter, widget: QWidget) -> None:
    """Clip painting to the rounded window."""
    # Pages have a window field that shadows QWidget.window().
    window = QWidget.window(widget)
    if window is None or window.isMaximized():
        return
    origin = widget.mapFrom(window, QPoint(0, 0))
    path = QPainterPath()
    path.addRoundedRect(QRectF(origin.x(), origin.y(), window.width(), window.height()), WINDOW_RADIUS, WINDOW_RADIUS)
    painter.setClipPath(path)


class CaptionButton(QPushButton):
    def __init__(self, kind: str) -> None:
        super().__init__()
        self.kind = kind
        self.setFixedSize(36, 32)
        self.setCursor(Qt.ArrowCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self._hover = False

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
        clip_to_window(painter, self)
        if self._hover:
            color = QColor("#e81123") if self.kind == "close" else QColor("#12161d")
            painter.fillRect(self.rect(), color)
        pen = QPen(QColor("#ffffff") if self._hover and self.kind == "close" else QColor("#d5dbe3" if self._hover else "#87909d"))
        pen.setWidthF(1.2)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        if self.kind == "min":
            painter.drawLine(12, 16, 24, 16)
        elif self.kind == "max":
            painter.drawRect(11, 10, 13, 12)
        elif self.kind == "restore":
            painter.drawRect(13, 12, 10, 9)
            painter.drawLine(16, 12, 16, 10)
            painter.drawLine(16, 10, 25, 10)
            painter.drawLine(25, 10, 25, 18)
        else:
            painter.drawLine(12, 11, 23, 22)
            painter.drawLine(23, 11, 12, 22)


class TitleBar(QWidget):
    """Frameless title bar; empty space drags the window."""

    def __init__(self, window) -> None:
        super().__init__()
        self._window = window
        self._drag_from: QPoint | None = None
        self.setObjectName("titlebar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(32)
        self.setCursor(Qt.ArrowCursor)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addStretch(1)

        self.min_button = CaptionButton("min")
        self.max_button = CaptionButton("max")
        self.close_button = CaptionButton("close")
        self.min_button.clicked.connect(window.showMinimized)
        self.max_button.clicked.connect(window.toggle_maximized)
        self.close_button.clicked.connect(window.close)
        layout.addWidget(self.min_button)
        layout.addWidget(self.max_button)
        layout.addWidget(self.close_button)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        clip_to_window(painter, self)
        painter.fillRect(self.rect(), QColor("#06080b"))
        super().paintEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and not self._window.isMaximized():
            handle = self._window.windowHandle()
            # Wayland cannot move the window from the client; startSystemMove must run on press.
            if handle is not None and handle.startSystemMove():
                self._drag_from = None
                event.accept()
                return
            self._drag_from = event.globalPosition().toPoint() - self._window.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_from is not None and event.buttons() & Qt.LeftButton:
            self._window.move(event.globalPosition().toPoint() - self._drag_from)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_from = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._window.toggle_maximized()
        super().mouseDoubleClickEvent(event)

    def set_maximized(self, maximized: bool) -> None:
        self.max_button.kind = "restore" if maximized else "max"
        self.max_button.update()
