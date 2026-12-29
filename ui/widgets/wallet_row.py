"""Wallet list row."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QRectF, Qt
from PySide6.QtGui import QColor, QCursor, QPainter, QPainterPath
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

_ROW = 72


def accounts_label(count: int) -> str:
    word = "account" if count == 1 else "accounts"
    return f"{count} {word}"


class GearButton(QPushButton):
    """Painted gear button."""

    def __init__(self, object_name: str = "walletGear", hover: str = "#e0e2ea") -> None:
        super().__init__()
        self.setObjectName(object_name)
        self.setCursor(Qt.PointingHandCursor)
        self.setFlat(True)
        self.setFixedSize(32, 32)
        self.setFocusPolicy(Qt.NoFocus)
        self._hover_color = QColor(hover)
        self._idle = QColor("#c0c7d4")
        self._hover = False
        self._watched = None

    def enterEvent(self, event) -> None:
        self._set_hover(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        # Qt.Popup can skip leaveEvent; hover follows the cursor.
        self._set_hover(self._pointer_over())
        super().leaveEvent(event)

    def showEvent(self, event) -> None:
        window = self.window()
        if window is not None and window is not self._watched:
            if self._watched is not None:
                self._watched.removeEventFilter(self)
            window.installEventFilter(self)
            self._watched = window
        super().showEvent(event)

    def hideEvent(self, event) -> None:
        if self._watched is not None:
            self._watched.removeEventFilter(self)
            self._watched = None
        super().hideEvent(event)

    def eventFilter(self, watched, event) -> bool:
        if event.type() in (QEvent.MouseMove, QEvent.HoverMove, QEvent.MouseButtonRelease):
            self._set_hover(self._pointer_over())
        return False

    def _pointer_over(self) -> bool:
        if not self.isVisible():
            return False
        return self.rect().contains(self.mapFromGlobal(QCursor.pos()))

    def _set_hover(self, hover: bool) -> None:
        if self._hover == hover:
            return
        self._hover = hover
        self.update()

    def paintEvent(self, _event) -> None:
        self._hover = self._pointer_over()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if self._hover and self.objectName() == "walletGear":
            path = QPainterPath()
            path.addEllipse(QRectF(self.rect()).adjusted(1, 1, -1, -1))
            painter.fillPath(path, QColor("#12161d"))
        color = self._hover_color if self._hover else self._idle
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        cx = self.width() / 2
        cy = self.height() / 2
        ring = QPainterPath()
        ring.addEllipse(QRectF(cx - 6.2, cy - 6.2, 12.4, 12.4))
        hole = QPainterPath()
        hole.addEllipse(QRectF(cx - 2.5, cy - 2.5, 5.0, 5.0))
        painter.drawPath(ring.subtracted(hole))
        for index in range(8):
            painter.save()
            painter.translate(cx, cy)
            painter.rotate(index * 45)
            painter.drawRoundedRect(QRectF(-1.7, -9.4, 3.4, 3.6), 0.7, 0.7)
            painter.restore()


class WalletRow(QWidget):
    def __init__(self, wallet, on_select, on_open, on_gear) -> None:
        super().__init__()
        self.wallet = wallet
        self._on_select = on_select
        self._on_open = on_open
        self.setObjectName("walletRow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(_ROW)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 8, 12, 8)
        layout.setSpacing(12)

        self.name = QLabel(wallet.name)
        self.name.setObjectName("walletName")
        self.name.setTextFormat(Qt.PlainText)
        self.accounts = QLabel(accounts_label(wallet.accounts))
        self.accounts.setObjectName("walletAccounts")
        # Labels must not eat the row click.
        self.name.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.accounts.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        self.gear = GearButton()
        self.gear.clicked.connect(lambda: on_gear(wallet, self.gear))

        name_row = QHBoxLayout()
        name_row.setContentsMargins(0, 0, 0, 0)
        name_row.setSpacing(8)
        name_row.addWidget(self.name, 1, Qt.AlignVCenter)
        name_row.addWidget(self.gear, 0, Qt.AlignVCenter)

        names = QVBoxLayout()
        names.setContentsMargins(0, 0, 0, 0)
        names.setSpacing(2)
        names.addLayout(name_row)
        names.addWidget(self.accounts)
        layout.addLayout(names, 1)
        self.set_selected(False)

    def set_edge(self, *, first: bool, last: bool) -> None:
        """First and last rows keep the card rounding on hover."""
        self.setProperty("first", "true" if first else "false")
        self.setProperty("last", "true" if last else "false")
        self._refresh_style()

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", "true" if selected else "false")
        self._refresh_style()

    def enterEvent(self, event) -> None:
        self.setProperty("hover", "true")
        self._refresh_style()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.setProperty("hover", "false")
        self._refresh_style()
        super().leaveEvent(event)

    def _refresh_style(self) -> None:
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._on_select(self.wallet)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._on_open(self.wallet)
        super().mouseDoubleClickEvent(event)
