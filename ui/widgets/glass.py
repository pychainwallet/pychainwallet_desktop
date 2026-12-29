"""Frosted-glass popup."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsBlurEffect,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QVBoxLayout,
    QWidget,
)


def blur_pixmap(source: QPixmap, radius: int = 22) -> QPixmap:
    """Blur a snapshot; Qt has no system frosted-glass blur."""
    scene = QGraphicsScene()
    item = QGraphicsPixmapItem(source)
    effect = QGraphicsBlurEffect()
    effect.setBlurRadius(radius)
    effect.setBlurHints(QGraphicsBlurEffect.QualityHint)
    item.setGraphicsEffect(effect)
    scene.addItem(item)
    result = QPixmap(source.size())
    result.fill(Qt.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.Antialiasing)
    scene.render(painter, QRectF(result.rect()), QRectF(source.rect()))
    painter.end()
    return result


class GlassPopup(QFrame):
    """Qt.Popup with a blurred window snapshot."""

    def __init__(self, parent, object_name: str) -> None:
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setObjectName(object_name)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._glass = QPixmap()
        wrap = QVBoxLayout(self)
        wrap.setContentsMargins(0, 0, 0, 0)
        wrap.setSpacing(0)
        self.content = QWidget()
        self.content.setAttribute(Qt.WA_TranslucentBackground, True)
        wrap.addWidget(self.content)

    def place_centered(self, window: QWidget) -> QPoint:
        """Center on the window. Qt.Popup uses screen coordinates."""
        self.adjustSize()
        origin = window.mapToGlobal(QPoint(0, 0))
        x = origin.x() + (window.width() - self.width()) // 2
        y = origin.y() + (window.height() - self.height()) // 2
        x = max(origin.x() + 8, min(x, origin.x() + window.width() - self.width() - 8))
        y = max(origin.y() + 8, min(y, origin.y() + window.height() - self.height() - 8))
        pos = QPoint(x, y)
        self.prepare_glass(window, pos)
        self.move(pos)
        return pos

    def prepare_glass(self, window: QWidget, global_pos: QPoint) -> None:
        local = window.mapFromGlobal(global_pos)
        pad = 24
        area = QRect(
            local.x() - pad,
            local.y() - pad,
            self.width() + pad * 2,
            self.height() + pad * 2,
        ).intersected(window.rect())
        shot = window.grab(area)
        if shot.isNull() or shot.width() < 2 or shot.height() < 2:
            self._glass = QPixmap()
            self.update()
            return
        blurred = blur_pixmap(shot)
        crop_x = local.x() - area.x()
        crop_y = local.y() - area.y()
        self._glass = blurred.copy(crop_x, crop_y, self.width(), self.height())
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
        painter.setClipPath(path)
        if self._glass.isNull():
            painter.fillPath(path, QColor("#1c1c1d"))
        else:
            painter.drawPixmap(0, 0, self._glass)
            painter.fillPath(path, QColor(28, 28, 30, 150))
        painter.setClipping(False)
        painter.setPen(QColor(255, 255, 255, 36))
        painter.drawPath(path)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_round()

    def _apply_round(self) -> None:
        self.clearMask()
        self.update()
