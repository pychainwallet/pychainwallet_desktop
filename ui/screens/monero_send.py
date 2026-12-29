"""Monero send form."""

from __future__ import annotations

import asyncio

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from walletcore import WalletServiceError
from walletcore.runtime.journal import log_screen, log_screen_error

from ui.screens.monero import _logo
from ui.style import EDGE
from ui.widgets.copy import PENDING, CopyValue, copyable_amount

_LOGO = 56
_NEED_PREVIEW = "Press Preview to build the transaction."
_ASSEMBLING = "Building the transaction. This may take a moment."
_FIELDS_CHANGED = "Address or amount changed. Press Preview again."
_SENDING = "Sending the transaction…"


class MoneroSendPage(QWidget):
    def __init__(self, window) -> None:
        super().__init__()
        self.window = window
        self.wallet_id = ""
        self.account_index = 0
        self._busy = False
        self._ready = False
        self._waiting_gen = None
        self._listener = self._on_status
        self._watching = False
        self._available_copy = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(EDGE, 16, EDGE, 16)
        layout.setSpacing(8)
        title = QLabel("Send")
        title.setObjectName("cardTitle")
        title.setAlignment(Qt.AlignCenter)
        self.logo = QLabel()
        self.logo.setObjectName("sendLogo")
        self.logo.setFixedSize(_LOGO, _LOGO)
        self.logo.setAlignment(Qt.AlignCenter)
        self.logo.setPixmap(_logo(_LOGO))
        self.available = CopyValue("", self._copy_available, "hint")
        self.available.setAlignment(Qt.AlignCenter)
        to_label = QLabel("to")
        to_label.setObjectName("fieldLabel")
        self.to = QLineEdit()
        self.to.setObjectName("sendField")
        amount_label = QLabel("amount")
        amount_label.setObjectName("fieldLabel")
        self.amount = QLineEdit()
        self.amount.setObjectName("sendField")
        self.to.returnPressed.connect(self.start_build)
        self.amount.returnPressed.connect(self.start_build)
        self.to.textChanged.connect(self._fields_changed)
        self.amount.textChanged.connect(self._fields_changed)
        self.build_button = QPushButton("Preview")
        self.build_button.setObjectName("listPrimary")
        self.build_button.setCursor(Qt.PointingHandCursor)
        self.build_button.clicked.connect(self.start_build)
        self.preview = QLabel(_NEED_PREVIEW)
        self.preview.setObjectName("preview")
        self.preview.setTextFormat(Qt.PlainText)
        self.preview.setWordWrap(True)
        self.preview.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self.preview.setCursor(Qt.IBeamCursor)
        self.preview.setFocusPolicy(Qt.ClickFocus)
        self.confirm_button = QPushButton("Confirm")
        self.confirm_button.setObjectName("listDanger")
        self.confirm_button.setCursor(Qt.PointingHandCursor)
        self.confirm_button.setEnabled(False)
        self.confirm_button.clicked.connect(self.start_send)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 4, 0, 4)
        buttons.setSpacing(12)
        buttons.addStretch(1)
        buttons.addWidget(self.build_button)
        buttons.addWidget(self.confirm_button)
        buttons.addStretch(1)

        layout.addWidget(title)
        layout.addWidget(self.logo, alignment=Qt.AlignHCenter)
        layout.addWidget(self.available)
        layout.addWidget(to_label)
        layout.addWidget(self.to)
        layout.addWidget(amount_label)
        layout.addWidget(self.amount)
        layout.addLayout(buttons)
        layout.addWidget(self.preview)
        layout.addStretch(1)

    def open_account(self, wallet_id: str, account_index: int, balance: str) -> None:
        self.wallet_id = wallet_id
        self.account_index = account_index
        self._busy = False
        self._ready = False
        self._waiting_gen = None
        shown = "…" if not balance or balance in PENDING else balance
        self._available_copy = "" if shown == "…" else f"{shown} XMR"
        self.available.setText(f"Available: {shown} XMR")
        self.available.setCursor(Qt.PointingHandCursor if copyable_amount(self._available_copy) else Qt.ArrowCursor)
        self.to.setPlaceholderText("Monero address")
        self.amount.setPlaceholderText("0.01, empty means max")
        self.to.blockSignals(True)
        self.amount.blockSignals(True)
        self.to.clear()
        self.amount.clear()
        self.to.blockSignals(False)
        self.amount.blockSignals(False)
        self._paint(_NEED_PREVIEW, False)
        self.confirm_button.setEnabled(False)
        self.build_button.setEnabled(True)
        if not self._watching:
            self.window.core.ctx.board.watch(self._listener)
            self._watching = True
        saved = self.window.core.ctx.board.get(self._key())
        if saved is not None:
            self._paint(saved.text, saved.failed)
            if saved.text in (_ASSEMBLING, _SENDING):
                self._waiting_gen = saved.generation
                self._busy = True
                self.build_button.setEnabled(False)
            elif saved.ready and not saved.failed and self.window.core.monero_draft_ready(
                self.wallet_id, self.account_index,
            ):
                self._waiting_gen = saved.generation
                self._ready = True
                self.confirm_button.setEnabled(True)
        held = self.window.core.monero_unresolved(self.wallet_id, self.account_index)
        if held:
            self._paint(held, True)
            self._ready = False
            self.confirm_button.setEnabled(False)
            self.build_button.setEnabled(False)
        log_screen("MoneroSendPage", f"opened account #{account_index}")
        self.to.setFocus()

    def _key(self) -> tuple:
        return (self.wallet_id, self.account_index, "xmr")

    def _fields_changed(self) -> None:
        if self.window.core.monero_unresolved(self.wallet_id, self.account_index):
            return
        if self._waiting_gen is None:
            return
        self._waiting_gen = None
        self._ready = False
        self.confirm_button.setEnabled(False)
        board = self.window.core.ctx.board
        board.put(self._key(), board.generation(self._key()), _FIELDS_CHANGED)

    def start_build(self) -> None:
        if self._busy:
            return
        held = self.window.core.monero_unresolved(self.wallet_id, self.account_index)
        if held:
            self._paint(held, True)
            self.build_button.setEnabled(False)
            return
        problem = self.window.core.monero_recipient_error(self.to.text())
        if problem:
            self._ready = False
            self.confirm_button.setEnabled(False)
            self._paint(problem, True)
            return
        if self.amount.text().strip():
            try:
                self.window.core.monero_amount_atomic(self.amount.text())
            except WalletServiceError as err:
                self._ready = False
                self.confirm_button.setEnabled(False)
                self._paint(str(err), True)
                return
        self._busy = True
        self._ready = False
        self.confirm_button.setEnabled(False)
        self.build_button.setEnabled(False)
        board = self.window.core.ctx.board
        generation = board.begin(self._key())
        self._waiting_gen = generation
        board.put(self._key(), generation, _ASSEMBLING)
        log_screen("MoneroSendPage", "preview button")
        asyncio.create_task(self._preview(
            generation, self._key(), self.wallet_id, self.account_index,
            self.to.text(), self.amount.text(),
        ))

    async def _preview(self, generation: int, key: tuple, wallet_id: str, account_index: int,
                       to: str, amount: str) -> None:
        board = self.window.core.ctx.board
        try:
            text = await self.window.core.preview_monero(
                wallet_id, account_index, to, amount,
            )
        except Exception as err:
            message = str(err)
            board.put(key, generation, message, failed=True)
            if self.isVisible() and key == self._key():
                self.window.show_alert(message, 5000)
            log_screen_error("MoneroSendPage", f"preview failed {type(err).__name__}")
            return
        board.put(key, generation, text, ready=True)

    def start_send(self) -> None:
        if self._busy or not self._ready or self._waiting_gen is None:
            return
        log_screen("MoneroSendPage", "confirm send button")
        self._busy = True
        self._ready = False
        self.confirm_button.setEnabled(False)
        self.build_button.setEnabled(False)
        generation = self._waiting_gen
        self.window.core.ctx.board.put(self._key(), generation, _SENDING)
        asyncio.create_task(self._send(
            generation, self._key(), self.wallet_id, self.account_index,
            self.to.text(), self.amount.text(),
        ))

    async def _send(self, generation: int, key: tuple, wallet_id: str, account_index: int,
                    to: str, amount: str) -> None:
        board = self.window.core.ctx.board
        try:
            tx_hash = await self.window.core.send_monero(
                wallet_id, account_index, to, amount,
            )
        except Exception as err:
            text = str(err)
            board.put(key, generation, text, failed=True)
            if self.isVisible() and key == self._key():
                self.window.show_alert(text, 5000)
            log_screen_error("MoneroSendPage", f"send failed {type(err).__name__}")
            return
        board.put(key, generation, f"Sent\n{tx_hash}")
        log_screen("MoneroSendPage", "transfer sent")

    def _on_status(self, key: tuple, status) -> None:
        if not self.isVisible() or key != self._key():
            return
        self._paint(status.text, status.failed)
        if status.text in (_ASSEMBLING, _SENDING):
            return
        self._busy = False
        self._ready = bool(status.ready) and status.generation == self._waiting_gen
        self.confirm_button.setEnabled(self._ready)
        held = self.window.core.monero_unresolved(self.wallet_id, self.account_index)
        self.build_button.setEnabled(not held)
        if held:
            self._ready = False
            self.confirm_button.setEnabled(False)

    def _paint(self, text: str, failed: bool) -> None:
        self.preview.setText(text)
        self.preview.setObjectName("previewFailed" if failed else "preview")
        self.preview.style().unpolish(self.preview)
        self.preview.style().polish(self.preview)

    def _copy_available(self, _text: str) -> None:
        if not copyable_amount(self._available_copy):
            return
        if self.window.core.ctx.copy_text(self._available_copy):
            log_screen("MoneroSendPage", "balance copied")
            self.window.show_alert("Balance copied")
