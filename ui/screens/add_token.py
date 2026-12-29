"""Add-token form. Lookup runs on the daemon."""

from __future__ import annotations

import asyncio

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from walletcore.runtime.journal import log_screen, log_screen_error

from ui.style import EDGE


class AddTokenPage(QWidget):
    def __init__(self, window) -> None:
        super().__init__()
        self.window = window
        self.wallet_id = ""
        self.account_number = 1
        self._future: asyncio.Future | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(EDGE, 16, EDGE, 16)
        layout.setSpacing(8)
        title = QLabel("Add token")
        title.setObjectName("cardTitle")
        title.setAlignment(Qt.AlignCenter)
        network_label = QLabel("network")
        network_label.setObjectName("fieldLabel")
        self.network = QLineEdit()
        self.network.setObjectName("sendField")
        self.network.setPlaceholderText("eth or tron")
        token_label = QLabel("token")
        token_label.setObjectName("fieldLabel")
        self.query = QLineEdit()
        self.query.setObjectName("sendField")
        self.query.setPlaceholderText("name or contract address")
        self.network.returnPressed.connect(self.query.setFocus)
        self.query.returnPressed.connect(self.start)
        self.find_button = QPushButton("Find")
        self.find_button.setObjectName("listPrimary")
        self.find_button.setCursor(Qt.PointingHandCursor)
        self.find_button.clicked.connect(self.start)
        self.status = QLabel("")
        self.status.setObjectName("hint")
        self.status.setAlignment(Qt.AlignCenter)
        self.status.setWordWrap(True)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 4, 0, 4)
        buttons.setSpacing(12)
        buttons.addStretch(1)
        buttons.addWidget(self.find_button)
        buttons.addStretch(1)
        layout.addWidget(title)
        layout.addWidget(network_label)
        layout.addWidget(self.network)
        layout.addWidget(token_label)
        layout.addWidget(self.query)
        layout.addLayout(buttons)
        layout.addWidget(self.status)
        layout.addStretch(1)

    def prepare(self, wallet_id: str, account_number: int) -> None:
        self.wallet_id = wallet_id
        self.account_number = account_number
        self.network.clear()
        self.query.clear()
        self.status.clear()
        self.find_button.setEnabled(True)
        log_screen("AddTokenPage", f"opened account {account_number}")
        self.network.setFocus()

    def start(self) -> None:
        network = self.network.text().strip().lower()
        query = self.query.text().strip()
        if network in ("btc", "bitcoin"):
            self.window.show_alert("Bitcoin has no contract tokens", 5000)
            return
        if network not in ("eth", "ethereum", "tron", "trx"):
            self.window.show_alert("Enter the network: eth or tron", 5000)
            return
        if not query:
            self.window.show_alert("Enter a name or a contract address", 5000)
            return
        if self._future is not None and not self._future.done():
            return
        log_screen("AddTokenPage", "token lookup handed to daemon")
        self.status.setText("Looking up the token…")
        self.find_button.setEnabled(False)
        future: asyncio.Future = asyncio.get_running_loop().create_future()
        self._future = future
        self.window.core.daemon.find_token(
            self.window.core.path, self.wallet_id, self.account_number, network, query, future,
        )
        asyncio.create_task(self._wait(future))

    async def _wait(self, future: asyncio.Future) -> None:
        try:
            kind, text = await future
        except asyncio.CancelledError:
            return
        if not self.isVisible():
            return
        self.find_button.setEnabled(True)
        self.status.clear()
        if kind == "ok":
            log_screen("AddTokenPage", "token added")
            self.window.account_page.reload()
            self.window.show_account_page()
            return
        log_screen_error("AddTokenPage", f"token lookup failed: {text}")
        self.window.show_alert(text, 5000)
