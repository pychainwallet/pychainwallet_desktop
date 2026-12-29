"""Send form. Daemon builds and broadcasts."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from walletcore import Holding
from walletcore.runtime.journal import log_screen, log_screen_error

from ui.style import EDGE
from ui.widgets.coin import coin_icon
from ui.widgets.copy import CopyValue, copyable_amount

_LOGO = 56

_ASSEMBLING = "Building the transaction. This may take a moment."
_SENDING = "Sending the transaction…"
_NEED_PREVIEW = "Press Preview to build the transaction."
_FIELDS_CHANGED = "Address or amount changed. Press Preview again."


class SendPage(QWidget):
    def __init__(self, window) -> None:
        super().__init__()
        self.window = window
        self.row: Holding | None = None
        self.wallet_id = ""
        self.account_number = 1
        self._busy = False
        self._waiting_gen = None
        self._listener = self._on_status
        self._watching = False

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
        self.available = CopyValue("", self._copy_available, "hint")
        self.available.setAlignment(Qt.AlignCenter)
        self._available_copy = ""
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

    def open_row(self, row: Holding, wallet_id: str, account_number: int) -> None:
        self.row = row
        self.wallet_id = wallet_id
        self.account_number = account_number
        self._busy = False
        self._waiting_gen = None
        form = self.window.core.send_form(row)
        self.logo.setPixmap(coin_icon(row, _LOGO, 12))
        amount = self.window.core.available_amount(row)
        self._available_copy = "" if amount in ("...", "…", "network error") else f"{amount} {row.symbol}"
        self.available.setText(f"Available: {amount} {row.symbol}")
        self.available.setCursor(Qt.PointingHandCursor if copyable_amount(self._available_copy) else Qt.ArrowCursor)
        self.to.setPlaceholderText(form.to_hint)
        self.amount.setPlaceholderText(f"{form.example}, empty means max")
        self.to.blockSignals(True)
        self.amount.blockSignals(True)
        self.to.clear()
        self.amount.clear()
        self.to.blockSignals(False)
        self.amount.blockSignals(False)
        self.preview.setObjectName("preview")
        self.preview.setText(_NEED_PREVIEW)
        self.confirm_button.setEnabled(False)
        self.build_button.setEnabled(True)
        if not self._watching:
            self.window.core.ctx.board.watch(self._listener)
            self._watching = True
        saved = self.window.core.ctx.board.get(self._key())
        if saved is not None:
            self._paint(saved.text, saved.failed)
            if saved.text == _ASSEMBLING:
                self._waiting_gen = saved.generation
                self._busy = True
            elif saved.text == _SENDING:
                # Keep busy until the in-flight send finishes.
                self._busy = True
                self.build_button.setEnabled(False)
            elif saved.ready and not saved.failed:
                self._waiting_gen = saved.generation
                self.confirm_button.setEnabled(True)
        log_screen("SendPage", f"opened {row.symbol} {row.address}")
        self.to.setFocus()

    def _key(self) -> tuple:
        return (self.wallet_id, self.account_number, self.row.key)

    def _fields_changed(self) -> None:
        if self._waiting_gen is None or self.row is None:
            return
        self._waiting_gen = None
        self.confirm_button.setEnabled(False)
        board = self.window.core.ctx.board
        board.put(
            self._key(),
            board.generation(self._key()),
            _FIELDS_CHANGED,
        )

    def start_build(self) -> None:
        if self._busy or self.row is None:
            return
        problem = self.window.core.recipient_error(self.row, self.to.text())
        if problem:
            log_screen_error("SendPage", "address failed format check")
            self._waiting_gen = None
            self.confirm_button.setEnabled(False)
            self._paint(problem, True)
            return
        log_screen("SendPage", "preview button")
        self._busy = True
        self.confirm_button.setEnabled(False)
        board = self.window.core.ctx.board
        generation = board.begin(self._key())
        self._waiting_gen = generation
        board.put(self._key(), generation, _ASSEMBLING)
        self.window.core.daemon.preview(
            self.window.core.path, self.wallet_id, self.account_number, self.row,
            self.to.text(), self.amount.text(), generation, self._key(),
        )

    def start_send(self) -> None:
        if self._busy or self._waiting_gen is None or self.row is None:
            return
        log_screen("SendPage", "confirm send button")
        self._busy = True
        self.confirm_button.setEnabled(False)
        self.build_button.setEnabled(False)
        generation = self._waiting_gen

        self._waiting_gen = None
        self.window.core.ctx.board.put(self._key(), generation, _SENDING)
        self.window.core.daemon.broadcast(
            self.window.core.path, self.wallet_id, self.account_number, self.row,
            self.to.text(), generation, self._key(),
        )

    def _on_status(self, key: tuple, status) -> None:
        if not self.isVisible() or self.row is None or key != self._key():
            return
        self._paint(status.text, status.failed)
        if status.text in (_ASSEMBLING, _SENDING):
            return
        self._busy = False
        ready = bool(status.ready) and status.generation == self._waiting_gen
        self.confirm_button.setEnabled(ready)
        self.build_button.setEnabled(True)

    def _paint(self, text: str, failed: bool) -> None:
        self.preview.setText(text)
        self.preview.setObjectName("previewFailed" if failed else "preview")
        self.preview.style().unpolish(self.preview)
        self.preview.style().polish(self.preview)

    def _copy_available(self, _text: str) -> None:
        if not copyable_amount(self._available_copy):
            return
        if self.window.core.ctx.copy_text(self._available_copy):
            log_screen("SendPage", "balance copied")
            self.window.show_alert("Balance copied")
