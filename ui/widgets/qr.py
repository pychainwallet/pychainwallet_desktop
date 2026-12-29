"""Address QR."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from ui.widgets.qr_matrix import qr_matrix


class QrView(QWidget):
    """Black modules on a white field. Quiet zone is 4 modules."""

    def __init__(self) -> None:
        super().__init__()
        self._matrix: list[list[bool]] = []
        self.setMinimumSize(180, 180)
        self.hide()

    def show_address(self, address: str) -> None:
        self._matrix = qr_matrix(address)
        self.show()
        self.update()

    def paintEvent(self, _event) -> None:
        if not self._matrix:
            return
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#ffffff"))
        n = len(self._matrix)
        border = 4
        cells = n + border * 2
        side = min(self.width(), self.height())
        module = max(1, side // cells)
        origin_x = (self.width() - module * cells) // 2
        origin_y = (self.height() - module * cells) // 2
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#000000"))
        for row, line in enumerate(self._matrix):
            for col, dark in enumerate(line):
                if dark:
                    painter.drawRect(
                        origin_x + (col + border) * module,
                        origin_y + (row + border) * module,
                        module,
                        module,
                    )
