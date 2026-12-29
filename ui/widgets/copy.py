"""Click-to-copy labels."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ui.widgets.chart import ShimmerBox

PENDING = frozenset({"", "...", "…"})


def short_address(address: str) -> str:
    """First 4 characters, ellipsis with spaces, last 4."""
    if len(address) <= 8:
        return address
    return f"{address[:4]} ... {address[-4:]}"


def compact_address(address: str) -> str:
    """Short token-row address: 0xa7...f41F, no spaces around the dots."""
    if len(address) <= 8:
        return address
    return f"{address[:4]}...{address[-4:]}"


def copyable_amount(text: str) -> bool:
    """Do not put an empty cell or a loading placeholder on the clipboard."""
    return bool(text) and text not in PENDING


class CopyValue(QLabel):
    """Click copies the text and does not open the row."""

    def __init__(self, text: str, on_copy, object_name: str) -> None:
        super().__init__(text)
        # Token names must not be treated as HTML.
        self.setTextFormat(Qt.PlainText)
        self._on_copy = on_copy
        self.setObjectName(object_name)
        self.setCursor(Qt.PointingHandCursor)

    def set_value(self, text: str) -> None:
        self.setText(text)
        self.setCursor(Qt.PointingHandCursor if copyable_amount(text) else Qt.ArrowCursor)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and copyable_amount(self.text()):
            self._on_copy(self.text())
            event.accept()
            return
        super().mousePressEvent(event)


class AmountCell(QWidget):
    """Amount cell; shimmer while pending."""

    def __init__(self, object_name: str, on_copy, width: int, height: int) -> None:
        super().__init__()
        self.setObjectName("coinNames")
        self.setAttribute(Qt.WA_StyledBackground, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.label = CopyValue("...", on_copy, object_name)
        self.label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.shimmer = ShimmerBox(height=height, width=width, radius=6)
        layout.addStretch(1)
        layout.addWidget(self.label)
        layout.addWidget(self.shimmer)
        self.set_value("...")

    def set_value(self, text: str) -> None:
        pending = text in PENDING
        self.label.set_value("" if pending else text)
        self.label.setVisible(not pending)
        self.shimmer.setVisible(pending)


class AddressLabel(QLabel):
    """Short address; click copies the full address."""

    def __init__(self, address: str, on_copy, *, compact: bool = False, object_name: str = "coinAddress") -> None:
        self._compact = compact
        super().__init__(self._shown(address))
        self._address = address
        self._on_copy = on_copy
        self.setObjectName(object_name)
        self.setCursor(Qt.PointingHandCursor)
        self.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)

    def _shown(self, address: str) -> str:
        return compact_address(address) if self._compact else short_address(address)

    def set_address(self, address: str) -> None:
        self._address = address
        self.setText(self._shown(address))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._on_copy(self._address)
            event.accept()
            return
        super().mousePressEvent(event)
