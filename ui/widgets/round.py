"""Rounded clipping for window content."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QWidget


def _blank_shot(widget: QWidget) -> QPixmap:
    """Empty pixmap matching widget size and device pixel ratio."""
    ratio = widget.devicePixelRatioF()
    shot = QPixmap(max(1, int(widget.width() * ratio)), max(1, int(widget.height() * ratio)))
    shot.setDevicePixelRatio(ratio)
    shot.fill(Qt.transparent)
    return shot


def _draw_clipped(widget: QWidget, shot: QPixmap, radius: int) -> None:
    painter = QPainter(widget)
    painter.setRenderHint(QPainter.Antialiasing)
    if radius > 0:
        path = QPainterPath()
        path.addRoundedRect(QRectF(widget.rect()), radius, radius)
        painter.setClipPath(path)
    painter.drawPixmap(0, 0, shot)


class RoundedBody(QWidget):
    """Window content clipped to rounded corners."""

    def __init__(self, radius: int) -> None:
        super().__init__()
        self._radius = radius
        self._rendering = False
        self.content = QWidget(self)
        self.content.installEventFilter(self)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

    def set_radius(self, radius: int) -> None:
        self._radius = radius
        self.update()

    def watch_tree(self) -> None:
        """Filter the tree so child paint stays inside the rounded clip."""
        self._watch(self.content)

    def _watch(self, widget: QWidget) -> None:
        widget.installEventFilter(self)
        for child in widget.findChildren(QWidget):
            child.installEventFilter(self)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.content.setGeometry(self.rect())

    def eventFilter(self, obj, event) -> bool:
        if event.type() == QEvent.ChildAdded:
            child = event.child()
            if isinstance(child, QWidget):
                self._watch(child)
        if self._rendering:
            return False
        if event.type() == QEvent.Paint and isinstance(obj, QWidget):
            if obj is self.content or self.content.isAncestorOf(obj):
                self.update()
                return True
        if event.type() == QEvent.UpdateRequest and isinstance(obj, QWidget):
            if obj is self.content or self.content.isAncestorOf(obj):
                self.update()
        return False

    def paintEvent(self, _event) -> None:
        if self.content.size() != self.size():
            self.content.setGeometry(self.rect())
        shot = _blank_shot(self)
        self._rendering = True
        try:
            self.content.render(shot)
        finally:
            self._rendering = False
        _draw_clipped(self, shot, self._radius)
