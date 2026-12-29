"""Wallet window."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QGridLayout,
    QLabel,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from walletcore.api import WalletCore
from walletcore.runtime.journal import log_screen

from ui.chrome import TitleBar
from ui.icon import APP_TITLE, apply_window_icon
from ui.style import WINDOW_RADIUS
from ui.widgets.header import BackButton, NetChip, NetPopup
from ui.screens.account import AccountPage
from ui.screens.add_token import AddTokenPage
from ui.screens.asset import AssetPage
from ui.screens.edit import EditPage
from ui.screens.monero import MoneroPage
from ui.screens.monero_account import MoneroAccountPage
from ui.screens.monero_send import MoneroSendPage
from ui.screens.phrase import PhrasePage
from ui.screens.pick_account import PickAccountPage
from ui.screens.send import SendPage
from ui.screens.unlock import UnlockPage
from ui.screens.wallet_list import WalletListPage

RADIUS = WINDOW_RADIUS
_DOT = {
    "green": "#30CF30",
    "yellow": "#FFD60A",
    "red": "#EB5545",
}


class WalletWindow(QWidget):
    def __init__(self, core: WalletCore) -> None:
        super().__init__()
        self.core = core
        self._stack_names: list[str] = []
        self._health_listener = self._apply_health
        self.setWindowTitle(APP_TITLE)
        apply_window_icon(self)
        self.resize(882, 648)
        self.setMinimumSize(820, 468)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.titlebar = TitleBar(self)
        root.addWidget(self.titlebar)

        header = QWidget()
        header.setFixedHeight(48)
        header.setObjectName("appHeader")
        header.setAttribute(Qt.WA_StyledBackground, True)
        header_row = QGridLayout(header)
        header_row.setContentsMargins(16, 0, 16, 0)
        header_row.setColumnStretch(0, 1)
        header_row.setColumnStretch(1, 1)
        header_row.setColumnStretch(2, 1)
        self.back_button = BackButton()
        self.back_button.clicked.connect(self.go_back)
        brand = QLabel(APP_TITLE)
        brand.setObjectName("brand")
        brand.setAlignment(Qt.AlignCenter)
        self.net_status = NetChip()
        self._net_popup = NetPopup(self)
        self.net_status.clicked.connect(self._open_net)
        header_row.addWidget(self.back_button, 0, 0, Qt.AlignLeft | Qt.AlignVCenter)
        header_row.addWidget(brand, 0, 1, Qt.AlignCenter)
        header_row.addWidget(self.net_status, 0, 2, Qt.AlignRight | Qt.AlignVCenter)
        root.addWidget(header)

        self.stack = QStackedWidget()
        self.unlock_page = UnlockPage(self)
        self.list_page = WalletListPage(self)
        self.account_page = AccountPage(self)
        self.monero_page = MoneroPage(self)
        self.monero_account_page = MoneroAccountPage(self)
        self.monero_send_page = MoneroSendPage(self)
        self.asset_page = AssetPage(self)
        self.send_page = SendPage(self)
        self.edit_page = EditPage(self)
        self.phrase_page = PhrasePage(self)
        self.pick_page = PickAccountPage(self)
        self.add_token_page = AddTokenPage(self)
        self._pages = {
            "unlock": self.unlock_page,
            "list": self.list_page,
            "account": self.account_page,
            "monero": self.monero_page,
            "monero_account": self.monero_account_page,
            "monero_send": self.monero_send_page,
            "asset": self.asset_page,
            "send": self.send_page,
            "edit": self.edit_page,
            "phrase": self.phrase_page,
            "pick": self.pick_page,
            "add_token": self.add_token_page,
        }
        for page in self._pages.values():
            self.stack.addWidget(page)
        root.addWidget(self.stack, 1)

        self.core.ctx.health.watch(self._health_listener)
        self._apply_health(self.core.ctx.health.level)
        self._on_closed = None
        self._alert = QLabel("", self)
        self._alert.setObjectName("copyAlert")
        # Node replies must not be treated as HTML.
        self._alert.setTextFormat(Qt.PlainText)
        self._alert.setAlignment(Qt.AlignCenter)
        self._alert.hide()
        self._alert_timer = QTimer(self)
        self._alert_timer.setSingleShot(True)
        self._alert_timer.timeout.connect(self._alert.hide)
        self.show_unlock()
        self._apply_round()

    def show_alert(self, text: str, ms: int = 1000) -> None:
        """Overlay alert; ms is the hide delay."""
        self._alert.setText(text)
        self._alert.adjustSize()
        self._place_alert()
        self._alert.show()
        self._alert.raise_()
        self._alert_timer.start(ms)

    def _place_alert(self) -> None:
        x = (self.width() - self._alert.width()) // 2
        y = self.titlebar.height() + 52
        self._alert.move(max(8, x), y)

    def closeEvent(self, event) -> None:
        event.accept()
        if self._on_closed is not None:
            self._on_closed()

    def show_unlock(self) -> None:
        self._stack_names = ["unlock"]
        self.unlock_page.prepare()
        self._show("unlock")

    def show_list(self) -> None:
        self._stack_names = ["list"]
        self.list_page.reload()
        self._show("list")

    def show_monero(self, wallet_id: str) -> None:
        self.monero_page.open_wallet(wallet_id)
        if "list" not in self._stack_names:
            self._stack_names = ["list"]
        self._push("monero")

    def show_monero_account(self, wallet_id: str, account_index: int) -> None:
        self.monero_account_page.open_account(wallet_id, account_index)
        self._push("monero_account")

    def show_monero_send(self, wallet_id: str, account_index: int, balance: str) -> None:
        self.monero_send_page.open_account(wallet_id, account_index, balance)
        self._push("monero_send")

    def show_account(self, wallet_id: str, account_number: int) -> None:
        self.account_page.open_wallet(wallet_id, account_number)
        # Back from the account goes to the list, not create/import.
        self._stack_names = ["list", "account"]
        self._show("account")

    def show_account_page(self) -> None:
        self._show("account")
        if self._stack_names and self._stack_names[-1] != "account":
            # Drop pages above the already-open account.
            while self._stack_names and self._stack_names[-1] != "account":
                self._stack_names.pop()
            if not self._stack_names:
                self._stack_names = ["list", "account"]
        self._refresh_nav()

    def show_asset(self, row, shown, wallet_id: str, account_number: int) -> None:
        self.asset_page.open_row(row, shown, wallet_id, account_number)
        self._push("asset")

    def show_send(self, row, wallet_id: str, account_number: int) -> None:
        self.send_page.open_row(row, wallet_id, account_number)
        self._push("send")

    def show_edit(self, mode: str, wallet_id: str | None = None) -> None:
        self.edit_page.prepare(mode, wallet_id)
        self._push("edit")

    def show_phrase(self, phrase: str, wallet_id: str) -> None:
        self.phrase_page.show_phrase(phrase, wallet_id)
        if self._stack_names and self._stack_names[-1] == "edit":
            self._stack_names[-1] = "phrase"
        else:
            self._push("phrase")
        self._show("phrase")

    def show_pick(self, total: int) -> None:
        self.pick_page.prepare(total)
        self._push("pick")

    def show_add_token(self, wallet_id: str, account_number: int) -> None:
        self.add_token_page.prepare(wallet_id, account_number)
        self._push("add_token")

    def go_back(self) -> None:
        if len(self._stack_names) <= 1:
            return
        current = self._stack_names.pop()
        if current == "add_token" and self.add_token_page._future is not None:
            future = self.add_token_page._future
            if not future.done():
                future.cancel()
        if current == "phrase":
            self.phrase_page.words.clear()
            self.phrase_page.phrase = ""
        target = self._stack_names[-1]
        if target == "list":
            self.list_page.reload()
        elif target == "account":
            self.account_page.reload()
        elif target == "monero":
            self.monero_page.reload()
        elif target == "monero_account":
            self.monero_account_page.reload()
        log_screen("WalletWindow", f"back → {target}")
        self._show(target)

    def _push(self, name: str) -> None:
        if not self._stack_names or self._stack_names[-1] != name:
            self._stack_names.append(name)
        self._show(name)

    def _show(self, name: str) -> None:
        self.stack.setCurrentWidget(self._pages[name])
        self._refresh_nav()

    def _refresh_nav(self) -> None:
        current = self._stack_names[-1] if self._stack_names else "unlock"
        self.back_button.setVisible(current not in ("unlock", "list"))

    def _open_net(self) -> None:
        if self._net_popup.isVisible():
            self._net_popup.close()
            return
        self._net_popup.open_under(self.net_status)

    def _apply_health(self, level: str) -> None:
        color = _DOT.get(level, _DOT["green"])
        self.net_status.set_color(color)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        if self.isMaximized():
            painter.fillRect(self.rect(), QColor("#000000"))
        else:
            path = QPainterPath()
            path.addRoundedRect(QRectF(self.rect()), RADIUS, RADIUS)
            painter.fillPath(path, QColor("#000000"))
        super().paintEvent(event)

    def toggle_maximized(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        self._apply_round()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_round()
        if self._alert.isVisible():
            self._place_alert()
        unlock = getattr(self, "unlock_page", None)
        if unlock is not None:
            unlock.place_prompt()
            unlock.refresh_glass()

    def _apply_round(self) -> None:
        titlebar = getattr(self, "titlebar", None)
        if titlebar is None:
            return
        maximized = self.isMaximized()
        titlebar.set_maximized(maximized)
        # QRegion masks alias; corners are painted instead.
        self.clearMask()
        self.update()
