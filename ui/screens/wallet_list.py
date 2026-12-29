"""Wallet list. Phrases are not shown."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from walletcore import WalletFileError
from walletcore.runtime.journal import log_screen

from ui.style import EDGE
from ui.widgets.coin import TokenList
from ui.widgets.confirm import ConfirmPopup
from ui.widgets.glass import GlassPopup
from ui.widgets.wallet_row import WalletRow


class WalletMenu(GlassPopup):
    def __init__(self, parent) -> None:
        super().__init__(parent, "walletMenu")
        self._layout = QVBoxLayout(self.content)
        self._layout.setContentsMargins(8, 8, 8, 8)
        self._layout.setSpacing(4)
        self.setFixedWidth(200)

    def fill(self, on_rename, on_delete) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for text, slot in (
            ("Rename", on_rename),
            ("Delete", on_delete),
        ):
            button = QPushButton(text)
            button.setObjectName("coinAction")
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(slot)
            self._layout.addWidget(button)
        self.adjustSize()
        self._apply_round()


class WalletListPage(QWidget):
    def __init__(self, window) -> None:
        super().__init__()
        self.window = window
        self.wallets = []
        self._rows: list[WalletRow] = []
        self._selected_id: str | None = None
        self._menu: WalletMenu | None = None
        self._menu_wallet = None
        self._confirm: ConfirmPopup | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 16, 0, 16)
        layout.setSpacing(10)

        title = QLabel("Wallets")
        title.setObjectName("cardTitle")
        title.setContentsMargins(EDGE, 0, EDGE, 0)
        self.error = QLabel("")
        self.error.setObjectName("error")
        self.error.setContentsMargins(EDGE, 0, EDGE, 0)

        self.list_host = QWidget()
        host_layout = QVBoxLayout(self.list_host)
        host_layout.setContentsMargins(EDGE, 0, EDGE, 0)
        host_layout.setSpacing(0)
        self.wallet_list = TokenList()
        self.list_layout = self.wallet_list.layout()
        host_layout.addWidget(self.wallet_list)
        host_layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.list_host)
        scroll.setObjectName("coinScroll")
        scroll.setFrameShape(QScrollArea.NoFrame)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(EDGE, 4, EDGE, 4)
        buttons.setSpacing(12)
        buttons.addStretch(1)
        for text, slot, kind in (
            ("Open", self.open_selected, "listPrimary"),
            ("Open Monero", self.open_monero, "listMonero"),
            ("Create", lambda: self.window.show_edit("create"), "listGhost"),
            ("Import", lambda: self.window.show_edit("import"), "listGhost"),
        ):
            button = QPushButton(text)
            button.setObjectName(kind)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(slot)
            buttons.addWidget(button)
        buttons.addStretch(1)

        hint = QLabel("simple secure open-source")
        hint.setObjectName("walletHint")
        hint.setAlignment(Qt.AlignCenter)
        hint.setContentsMargins(EDGE, 0, EDGE, 0)

        layout.addWidget(title)
        layout.addWidget(self.error)
        layout.addWidget(scroll, 1)
        layout.addLayout(buttons)
        layout.addWidget(hint)

    def reload(self) -> None:
        log_screen("WalletListScreen", "→ core.list_wallets()")
        try:
            self.wallets = self.window.core.list_wallets()
        except WalletFileError as err:
            self.error.setText(f"Wallet file: {err}")
            return
        self.error.clear()
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._rows = []
        if not self.wallets:
            empty = QLabel("No wallets yet. Create one or import a phrase.")
            empty.setObjectName("walletHint")
            empty.setWordWrap(True)
            empty.setContentsMargins(16, 16, 16, 16)
            self.list_layout.addWidget(empty)
            self.wallet_list.setVisible(True)
            self._selected_id = None
            return
        known = {wallet.id for wallet in self.wallets}
        if self._selected_id not in known:
            self._selected_id = None
        last = len(self.wallets) - 1
        for index, wallet in enumerate(self.wallets):
            row = WalletRow(wallet, self._select, self._open_wallet, self._open_menu)
            row.set_edge(first=index == 0, last=index == last)
            row.set_selected(wallet.id == self._selected_id)
            self.list_layout.addWidget(row)
            self._rows.append(row)
        self.wallet_list.setVisible(True)

    def _selected(self):
        for wallet in self.wallets:
            if wallet.id == self._selected_id:
                return wallet
        return None

    def _select(self, wallet) -> None:
        self._selected_id = wallet.id
        for row in self._rows:
            row.set_selected(row.wallet.id == wallet.id)

    def _open_wallet(self, wallet) -> None:
        self._selected_id = wallet.id
        self.open_selected()

    def open_selected(self) -> None:
        wallet = self._selected()
        if wallet is None:
            self.window.show_alert("Select a wallet first", 5000)
            return
        log_screen("WalletListScreen", f"→ AccountScreen({wallet.name}, id={wallet.id})")
        self.window.show_account(wallet.id, wallet.last_account)

    def open_monero(self) -> None:
        wallet = self._selected()
        if wallet is None:
            self.window.show_alert("Select a wallet first", 5000)
            return
        log_screen("WalletListScreen", f"→ MoneroScreen({wallet.name}, id={wallet.id})")
        self.window.show_monero(wallet.id)

    def _open_menu(self, wallet, anchor: QWidget) -> None:
        self._select(wallet)
        self._menu_wallet = wallet
        if self._menu is None:
            self._menu = WalletMenu(self.window)
        self._menu.fill(self._rename_from_menu, self._delete_from_menu)
        self._menu.adjustSize()
        below = anchor.mapToGlobal(QPoint(anchor.width() - self._menu.width(), anchor.height() + 4))
        left_limit = self.window.mapToGlobal(QPoint(EDGE, 0)).x()
        right_limit = self.window.mapToGlobal(QPoint(self.window.width() - EDGE, 0)).x()
        x = min(max(below.x(), left_limit), right_limit - self._menu.width())
        pos = QPoint(x, below.y())
        self._menu.prepare_glass(self.window, pos)
        self._menu.move(pos)
        self._menu.show()

    def _rename_from_menu(self) -> None:
        if self._menu is not None:
            self._menu.close()
        wallet = self._menu_wallet
        if wallet is None:
            return
        self.window.show_edit("rename", wallet.id)

    def _delete_from_menu(self) -> None:
        if self._menu is not None:
            self._menu.close()
        wallet = self._menu_wallet
        if wallet is None:
            return
        if self._confirm is None:
            self._confirm = ConfirmPopup(self.window)
        self._confirm.ask(
            f"Delete {wallet.name}? Its phrase will be erased from this computer. "
            "Without your own copy of the phrase the money is lost forever.",
            "Delete",
            lambda: self._delete(wallet),
        )

    def _delete(self, wallet) -> None:
        log_screen("WalletListScreen", f"delete {wallet.name}, id={wallet.id}")
        try:
            self.window.core.delete_wallet(wallet.id)
        except WalletFileError as err:
            self.error.setText(f"Wallet file: {err}")
            return
        self.reload()
