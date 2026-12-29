"""Coin row, logo, and token list."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from walletcore import Holding

from ui.catalog import asset_name, asset_subtitle, logo_path
from ui.fonts import MONO_FAMILY, UI_FAMILY
from ui.widgets.copy import AddressLabel, AmountCell

_ICON = 40
_ROW = 72
_CARD_RADIUS = 12


def coin_icon(row: Holding, size: int, font_size: int = 8) -> QPixmap:
    """Round logo, or a gray circle with the ticker if the file is missing."""
    path = logo_path(row)
    source = QPixmap(str(path)) if path is not None else QPixmap()
    canvas = QPixmap(size, size)
    canvas.fill(Qt.transparent)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing)
    clip = QPainterPath()
    clip.addEllipse(0, 0, size, size)
    painter.setClipPath(clip)
    if source.isNull():
        painter.fillPath(clip, QColor("#3a3a3c"))
        painter.setPen(QColor("#e0e2ea"))
        painter.setFont(QFont(UI_FAMILY, font_size, QFont.Bold))
        painter.drawText(canvas.rect(), Qt.AlignCenter, row.symbol[:4])
    else:
        painter.drawPixmap(0, 0, size, size, source)
    painter.end()
    return canvas


def copy_glyph(size: int = 18, color: str = "#C0C7D4") -> QPixmap:
    canvas = QPixmap(size, size)
    canvas.fill(Qt.transparent)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(color))
    pen.setWidthF(1.4)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    painter.drawRoundedRect(QRectF(5.4, 1.4, 10.4, 11.0), 1.6, 1.6)
    painter.drawRoundedRect(QRectF(1.6, 5.2, 10.4, 11.0), 1.6, 1.6)
    painter.end()
    return canvas


class AddTokenButton(QPushButton):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("addTokenPlus")
        self.setCursor(Qt.PointingHandCursor)
        self.setFlat(True)
        self.setFixedSize(36, 36)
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
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addEllipse(rect)
        painter.fillPath(path, QColor("#191F28") if self._hover else QColor("#12161D"))
        painter.setPen(QPen(QColor("#1D222B"), 1))
        painter.drawPath(path)
        pen = QPen(QColor("#E0E2EA"))
        pen.setWidthF(1.8)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        cx = self.width() / 2
        cy = self.height() / 2
        arm = 6.0
        painter.drawLine(cx - arm, cy, cx + arm, cy)
        painter.drawLine(cx, cy - arm, cx, cy + arm)


class TokenList(QFrame):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("tokenList")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, _CARD_RADIUS, _CARD_RADIUS)
        painter.fillPath(path, QColor("#06080B"))
        painter.setPen(QPen(QColor("#1D222B"), 1))
        painter.drawPath(path)


class TokenAddress(QWidget):
    def __init__(self, address: str, on_copy, on_open=None) -> None:
        super().__init__()
        self._on_copy = on_copy
        self._on_open = on_open
        self._address = address
        self.setObjectName("tokenAddressChip")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.setFixedHeight(32)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(8)
        self.label = AddressLabel(address, on_copy, compact=True, object_name="tokenAddress")
        self.label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.glyph = QLabel()
        self.glyph.setObjectName("tokenCopyIcon")
        self.glyph.setPixmap(copy_glyph())
        self.glyph.setFixedSize(18, 18)
        self.glyph.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        layout.addWidget(self.label)
        layout.addWidget(self.glyph)
        self._sync_width()

    def _sync_width(self) -> None:
        """Keep the 20px address from clipping."""
        font = QFont(MONO_FAMILY)
        font.setPixelSize(20)
        font.setWeight(QFont.Medium)
        text_width = QFontMetrics(font).horizontalAdvance(self.label.text())
        self.setMinimumWidth(text_width + 8 + 8 + 8 + 18)

    def set_address(self, address: str) -> None:
        self._address = address
        self.label.set_address(address)
        self._sync_width()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:

            on_glyph = self.glyph.geometry().contains(event.position().toPoint())
            if self._on_open is not None and not on_glyph:
                self._on_open()
            else:
                self._on_copy(self._address)
            event.accept()
            return
        super().mousePressEvent(event)

    def enterEvent(self, event) -> None:
        self.setProperty("hover", "true")
        self.style().unpolish(self)
        self.style().polish(self)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.setProperty("hover", "false")
        self.style().unpolish(self)
        self.style().polish(self)
        super().leaveEvent(event)


class CoinRow(QWidget):
    def __init__(self, row: Holding, address: str, on_open, on_copy, on_more, on_copy_balance) -> None:
        super().__init__()
        self.row = row
        self._on_open = on_open
        self._on_more = on_more
        self.setObjectName("tokenRow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(_ROW)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 12, 10, 12)
        layout.setSpacing(10)

        self.icon = QLabel()
        self.icon.setObjectName("coinIcon")
        self.icon.setFixedSize(_ICON, _ICON)
        self.icon.setPixmap(coin_icon(row, _ICON, font_size=10))

        names_host = QWidget()
        names_host.setObjectName("coinNames")
        names_host.setAttribute(Qt.WA_StyledBackground, True)
        names_host.setFixedWidth(150)
        names = QVBoxLayout(names_host)
        names.setContentsMargins(0, 0, 0, 0)
        names.setSpacing(2)
        self.name = QLabel(asset_name(row))
        self.name.setObjectName("tokenName")
        self.name.setTextFormat(Qt.PlainText)
        self.subtitle = QLabel(asset_subtitle(row))
        self.subtitle.setObjectName("tokenSubtitle")
        self.subtitle.setTextFormat(Qt.PlainText)
        names.addWidget(self.name)
        names.addWidget(self.subtitle)

        self.address = TokenAddress(address, on_copy)

        amounts_host = QWidget()
        amounts_host.setObjectName("coinNames")
        amounts_host.setAttribute(Qt.WA_StyledBackground, True)
        amounts = QVBoxLayout(amounts_host)
        amounts.setContentsMargins(0, 0, 0, 0)
        amounts.setSpacing(2)
        self.usd = AmountCell("tokenUsd", on_copy_balance, 78, 16)
        self.native = AmountCell("tokenNative", on_copy_balance, 88, 14)
        amounts.addWidget(self.usd)
        amounts.addWidget(self.native)
        self._amounts_host = amounts_host

        self.more = QPushButton("⋮")
        self.more.setObjectName("tokenMore")
        self.more.setCursor(Qt.PointingHandCursor)
        self.more.setFixedSize(32, 32)
        self.more.clicked.connect(self._more_clicked)

        layout.addWidget(self.icon, 0, Qt.AlignVCenter)
        layout.addWidget(names_host, 0, Qt.AlignVCenter)
        layout.addWidget(self.address, 0, Qt.AlignVCenter)
        layout.addStretch(1)
        layout.addWidget(amounts_host, 0, Qt.AlignVCenter)
        layout.addWidget(self.more, 0, Qt.AlignVCenter)

        # Amounts stay clickable so they copy instead of opening the row.
        for widget in (self.icon, names_host, self.name, self.subtitle):
            widget.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def set_edge(self, *, first: bool, last: bool) -> None:
        """First and last rows keep the card rounding on hover."""
        self.setProperty("first", "true" if first else "false")
        self.setProperty("last", "true" if last else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def _more_clicked(self) -> None:
        self._on_more(self.row, self.more)

    def set_amounts(self, usd: str, native: str) -> None:
        self.usd.set_value(usd)
        self.native.set_value(native)
        usd_font = QFont(UI_FAMILY)
        usd_font.setPixelSize(16)
        usd_font.setWeight(QFont.DemiBold)
        native_font = QFont(MONO_FAMILY)
        native_font.setPixelSize(14)
        width = max(
            QFontMetrics(usd_font).horizontalAdvance(self.usd.label.text()),
            QFontMetrics(native_font).horizontalAdvance(self.native.label.text()),
            72,
        )
        self._amounts_host.setMinimumWidth(width)

    def set_address(self, address: str) -> None:
        self.address.set_address(address)

    def enterEvent(self, event) -> None:
        self.setProperty("hover", "true")
        self.style().unpolish(self)
        self.style().polish(self)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.setProperty("hover", "false")
        self.style().unpolish(self)
        self.style().polish(self)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._on_open(self.row)
        super().mousePressEvent(event)
