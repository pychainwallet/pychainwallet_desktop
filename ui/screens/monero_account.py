"""Monero account screen."""

from __future__ import annotations

import asyncio
from decimal import Decimal, InvalidOperation

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from walletcore import MoneroAddressRow, WalletFileError, WalletServiceError
from walletcore.runtime.journal import log_screen, log_screen_error

from ui.screens.asset import ReceivePopup, TxCard
from ui.screens.monero import _logo
from ui.fonts import UI_FAMILY
from ui.style import EDGE
from ui.widgets.coin import TokenAddress, TokenList
from ui.widgets.copy import PENDING, CopyValue, copyable_amount


class AddressRow(QWidget):
    """Address row; click selects it for receive."""

    def __init__(self, row: MoneroAddressRow, on_copy, on_pick) -> None:
        super().__init__()
        self.row = row
        self._on_pick = on_pick
        self.setObjectName("tokenRow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(72)
        self.setCursor(Qt.PointingHandCursor)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        self.title = QLabel(row.title)
        self.title.setObjectName("tokenName")
        self.title.setFixedWidth(180)
        self.title.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        # Click selects; only the copy mark copies.
        self.address = TokenAddress(row.address, on_copy, lambda: on_pick(row))
        layout.addWidget(self.title, 0, Qt.AlignVCenter)
        layout.addWidget(self.address, 0, Qt.AlignVCenter)
        layout.addStretch(1)

    def set_edge(self, *, first: bool, last: bool) -> None:
        self.setProperty("first", "true" if first else "false")
        self.setProperty("last", "true" if last else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", "true" if selected else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._on_pick(self.row)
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


class MoneroAccountPage(QWidget):
    def __init__(self, window) -> None:
        super().__init__()
        self.window = window
        self.wallet_id = ""
        self.account_index = 0
        self._addresses: list[MoneroAddressRow] = []
        self._selected: MoneroAddressRow | None = None
        self._balance = ""
        self._price_task: asyncio.Task | None = None
        self._market_price: str | None = None
        self._receive: ReceivePopup | None = None
        self._pending_receive = None
        self._shown = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 16, 0, 16)
        root.setSpacing(10)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(page)
        scroll.setObjectName("coinScroll")
        scroll.setFrameShape(QScrollArea.NoFrame)
        outer.addWidget(scroll)

        head = QHBoxLayout()
        head.setContentsMargins(EDGE, 0, EDGE, 0)
        self.title = QLabel("")
        self.title.setObjectName("assetTitle")
        head.addWidget(self.title, 1)

        self.balance_caption = QLabel("Your balance")
        self.balance_caption.setObjectName("assetSection")
        self.balance_caption.setContentsMargins(EDGE, 8, EDGE, 0)

        self.balance_row = QWidget()
        self.balance_row.setObjectName("coinRow")
        self.balance_row.setAttribute(Qt.WA_StyledBackground, True)
        balance_layout = QHBoxLayout(self.balance_row)
        balance_layout.setContentsMargins(10, 8, 10, 8)
        balance_layout.setSpacing(12)
        self.row_icon = QLabel()
        self.row_icon.setFixedSize(30, 30)
        self.row_icon.setPixmap(_logo(30))
        names = QVBoxLayout()
        names.setContentsMargins(0, 0, 0, 0)
        names.setSpacing(2)
        self.row_name = QLabel("Monero")
        self.row_name.setObjectName("coinName")
        self.row_sub = QLabel("XMR")
        self.row_sub.setObjectName("coinSubtitle")
        names.addWidget(self.row_name)
        names.addWidget(self.row_sub)
        amounts = QVBoxLayout()
        amounts.setContentsMargins(0, 0, 0, 0)
        self.usd = CopyValue("", self.copy_balance, "coinUsd")
        self.usd.setAlignment(Qt.AlignRight)
        self.native = CopyValue("", self.copy_balance, "coinNative")
        self.native.setAlignment(Qt.AlignRight)
        amounts.addWidget(self.usd)
        amounts.addWidget(self.native)
        balance_layout.addWidget(self.row_icon)
        balance_layout.addLayout(names, 1)
        balance_layout.addLayout(amounts)
        balance_wrap = QHBoxLayout()
        balance_wrap.setContentsMargins(EDGE, 0, EDGE, 0)
        balance_wrap.addWidget(self.balance_row)

        actions = QHBoxLayout()
        actions.setContentsMargins(EDGE, 4, EDGE, 4)
        actions.setSpacing(12)
        actions.addStretch(1)
        self.send_button = QPushButton("Send")
        self.send_button.setObjectName("listPrimary")
        self.send_button.setCursor(Qt.PointingHandCursor)
        self.send_button.clicked.connect(self.send)
        self.receive_button = QPushButton("Receive")
        self.receive_button.setObjectName("listGhost")
        self.receive_button.setCursor(Qt.PointingHandCursor)
        self.receive_button.clicked.connect(self.receive)
        actions.addWidget(self.send_button)
        actions.addWidget(self.receive_button)
        actions.addStretch(1)

        addresses_row = QHBoxLayout()
        addresses_row.setContentsMargins(EDGE, 0, EDGE, 0)
        self.addresses_caption = QLabel("ADDRESSES")
        self.addresses_caption.setObjectName("tokensCaption")
        caption_font = QFont(UI_FAMILY)
        caption_font.setPixelSize(12)
        caption_font.setWeight(QFont.DemiBold)
        caption_font.setLetterSpacing(QFont.AbsoluteSpacing, 0.4)
        self.addresses_caption.setFont(caption_font)
        addresses_row.addWidget(self.addresses_caption, 0, Qt.AlignVCenter)
        addresses_row.addStretch(1)
        self.create_button = QPushButton("Create address")
        self.create_button.setObjectName("moneroCreate")
        self.create_button.setCursor(Qt.PointingHandCursor)
        self.create_button.clicked.connect(self.create_address)
        addresses_row.addWidget(self.create_button, 0, Qt.AlignVCenter)

        list_host = QWidget()
        host_layout = QHBoxLayout(list_host)
        host_layout.setContentsMargins(EDGE, 0, EDGE, 0)
        self.address_list = TokenList()
        self.list_layout = self.address_list.layout()
        host_layout.addWidget(self.address_list)

        rule_row = QHBoxLayout()
        rule_row.setContentsMargins(EDGE, 4, EDGE, 4)
        self.rule = QFrame()
        self.rule.setObjectName("accountRule")
        self.rule.setFrameShape(QFrame.HLine)
        self.rule.setFixedHeight(1)
        rule_row.addWidget(self.rule)

        explorer_wrap = QHBoxLayout()
        explorer_wrap.setContentsMargins(EDGE, 8, EDGE, 4)
        self.explorer_box = QFrame()
        self.explorer_box.setObjectName("explorerBox")
        self.explorer_box.setAttribute(Qt.WA_StyledBackground, True)
        explorer_line = QHBoxLayout(self.explorer_box)
        explorer_line.setContentsMargins(16, 12, 16, 12)
        explorer_line.setSpacing(6)
        explorer_line.addStretch(1)
        explorer_ask = QLabel("Can't find your transaction?")
        explorer_ask.setObjectName("explorerAsk")
        self.explorer_link = QLabel("Check explorer")
        self.explorer_link.setObjectName("explorerLink")
        self.explorer_link.setCursor(Qt.PointingHandCursor)
        self.explorer_link.mousePressEvent = self._open_explorer
        explorer_line.addWidget(explorer_ask)
        explorer_line.addWidget(self.explorer_link)
        explorer_line.addStretch(1)
        explorer_wrap.addWidget(self.explorer_box)

        self.history_host = QWidget()
        self.history_layout = QVBoxLayout(self.history_host)
        self.history_layout.setContentsMargins(EDGE, 0, EDGE, 0)
        self.history_layout.setSpacing(2)

        root.addLayout(head)
        root.addWidget(self.balance_caption)
        root.addLayout(balance_wrap)
        root.addLayout(actions)
        root.addLayout(addresses_row)
        root.addWidget(list_host)
        root.addLayout(rule_row)
        root.addLayout(explorer_wrap)
        root.addWidget(self.history_host)
        root.addStretch(1)

        self._timer = QTimer(self)
        self._timer.setInterval(3000)
        self._timer.timeout.connect(self.reload)

    def open_account(self, wallet_id: str, account_index: int) -> None:
        self.wallet_id = wallet_id
        self.account_index = account_index
        self._selected = None
        self._shown = None
        self._pending_receive = None
        self.window.core.request_monero_chart(7)
        self.reload()
        self._ask_price()
        self._timer.start()
        log_screen("MoneroAccountPage", f"opened account #{account_index}")

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def reload(self) -> None:
        if not self.wallet_id:
            return
        # Rebuilding the list would close the receive popup.
        if self._receive is not None and self._receive.isVisible():
            return
        try:
            view = self.window.core.open_monero_account(self.wallet_id, self.account_index)
        except (WalletFileError, WalletServiceError) as err:
            self.window.show_alert(str(err), 5000)
            return
        chart, price, _change = self.window.core.monero_chart(7)
        if price:
            self._market_price = price
        signature = (
            view.title, view.balance, self._market_price,
            tuple((item.index, item.address) for item in view.addresses),
            tuple((item.get("title"), item.get("subtitle"), item.get("amount")) for item in view.history_items),
            None if self._selected is None else self._selected.index,
        )
        if signature == self._shown:
            return
        self._shown = signature
        self.title.setText(view.title)
        self._balance = view.balance
        self._addresses = list(view.addresses)
        if self._selected is not None:
            known = {item.index: item for item in self._addresses}
            self._selected = known.get(self._selected.index)
        self._paint_balance()
        self._fill_addresses()
        self._fill_history(view.history_items)

    def _paint_balance(self) -> None:
        native = "..." if not self._balance or self._balance in PENDING else f"{self._balance} XMR"
        self.native.set_value(native)
        self.usd.set_value(self._usd_text(self._balance))

    def _fill_addresses(self) -> None:
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        last = len(self._addresses) - 1
        for index, row in enumerate(self._addresses):
            widget = AddressRow(row, self.copy_text, self.pick_address)
            widget.set_edge(first=index == 0, last=index == last)
            widget.set_selected(self._selected is not None and self._selected.index == row.index)
            self.list_layout.addWidget(widget)

    def _fill_history(self, items: list[dict]) -> None:
        while self.history_layout.count():
            taken = self.history_layout.takeAt(0)
            widget = taken.widget()
            if widget is not None:
                widget.deleteLater()
        if not items:
            empty = QLabel("No transactions yet")
            empty.setObjectName("hint")
            self.history_layout.addWidget(empty)
            self.history_layout.addStretch(1)
            return
        last_day = None
        for item in items:
            day = item.get("day")
            if day != last_day:
                label = QLabel(day or "")
                label.setObjectName("txDay")
                self.history_layout.addWidget(label)
                last_day = day
            self.history_layout.addWidget(TxCard(item, self.copy_text, self.copy_balance))
        self.history_layout.addStretch(1)

    def pick_address(self, row: MoneroAddressRow) -> None:
        """Select address without rebuilding the list."""
        self._selected = row
        for widget in self.address_list.findChildren(AddressRow):
            widget.set_selected(widget.row.index == row.index)
        log_screen("MoneroAccountPage", f"address selected {row.title}")

    def create_address(self) -> None:
        try:
            log_screen("MoneroAccountPage", "→ core.create_monero_address()")
            self.window.core.create_monero_address(self.wallet_id, self.account_index)
        except (WalletFileError, WalletServiceError) as err:
            self.window.show_alert(str(err), 5000)
            return
        self._shown = None
        self.reload()

    def receive(self) -> None:
        address = self._receive_address()
        if address is None:
            self.window.show_alert("Click an address in the list", 5000)
            return
        # Qt.Popup opened on this click would close on button release.
        self._pending_receive = address
        QTimer.singleShot(0, self._open_receive)

    def _open_receive(self) -> None:
        address = self._pending_receive
        self._pending_receive = None
        if address is None or not self.isVisible():
            return
        if self._receive is None:
            self._receive = ReceivePopup(self.window)
        self._receive.show_coin("XMR", address.address, lambda: self.copy_text(address.address))
        self._receive.place_centered(self.window)
        self._receive.show()
        self._receive.raise_()
        self._receive.activateWindow()
        log_screen("MoneroAccountPage", f"Receive {address.title}")

    def _receive_address(self) -> MoneroAddressRow | None:
        if len(self._addresses) == 1:
            return self._addresses[0]
        return self._selected

    def send(self) -> None:
        try:
            ready = self.window.core.monero_send_ready(self.wallet_id)
            unlocked = self.window.core.monero_unlocked(self.wallet_id, self.account_index)
        except (WalletFileError, WalletServiceError) as err:
            self.window.show_alert(str(err), 5000)
            return
        except Exception as err:
            log_screen_error("MoneroAccountPage", f"send did not open: {type(err).__name__}")
            self.window.show_alert("Could not open send", 5000)
            return
        if not ready:
            log_screen_error("MoneroAccountPage", "send: not synchronized")
            self.window.show_alert("Please connect and wait for synchronization", 5000)
            return
        log_screen("MoneroAccountPage", "→ MoneroSendPage")
        self.window.show_monero_send(self.wallet_id, self.account_index, unlocked)

    def _open_explorer(self, event) -> None:
        if event.button() != Qt.LeftButton:
            return
        address = ""
        if self._selected is not None:
            address = self._selected.address
        elif self._addresses:
            address = self._addresses[0].address
        url = self.window.core.monero_explorer_url(address)
        QDesktopServices.openUrl(QUrl(url))
        log_screen("MoneroAccountPage", "explorer")
        event.accept()

    def copy_text(self, address: str) -> None:
        if not address:
            return
        if self.window.core.ctx.copy_text(address):
            log_screen("MoneroAccountPage", "address copied")
            self.window.show_alert("Address copied")
            return
        self.window.show_alert("Clipboard did not accept the text", 5000)

    def copy_balance(self, text: str) -> None:
        if not copyable_amount(text):
            return
        if self.window.core.ctx.copy_text(text):
            log_screen("MoneroAccountPage", "balance copied")
            self.window.show_alert("Balance copied")
            return
        self.window.show_alert("Clipboard did not accept the text", 5000)

    def _usd_text(self, balance: str) -> str:
        if not balance or balance in PENDING:
            return "..."
        price = self._price_number()
        if price is None:
            return "..."
        try:
            total = Decimal(balance) * price
        except (InvalidOperation, ValueError):
            return "..."
        return f"{total.quantize(Decimal('0.01'))} $"

    def _price_number(self) -> Decimal | None:
        text = self._market_price or ""
        if not text or text in PENDING or text == "n/a":
            return None
        cleaned = text.replace("$", "").replace(" ", "").replace(",", "")
        try:
            return Decimal(cleaned)
        except InvalidOperation:
            return None

    def _ask_price(self) -> None:
        if self._price_task is not None and not self._price_task.done():
            return
        if self._price_number() is not None:
            return
        self._price_task = asyncio.create_task(self._load_price())

    async def _load_price(self) -> None:
        try:
            price = await self.window.core.xmr_usd()
        except Exception as err:
            log_screen_error("MoneroAccountPage", f"price failed to load: {type(err).__name__}")
            return
        if price and price not in PENDING and price != "n/a":
            self._market_price = price
            self._shown = None
            if self.isVisible():
                self._paint_balance()
