"""Pick an account number. Does not write the wallet file."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from walletcore.runtime.journal import log_screen


class PickAccountPage(QWidget):
    def __init__(self, window) -> None:
        super().__init__()
        self.window = window
        self.total = 1
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 16)
        title = QLabel("Account number")
        title.setObjectName("cardTitle")
        self.hint = QLabel("")
        self.hint.setObjectName("hint")
        self.number = QLineEdit()
        self.number.setPlaceholderText("number")
        self.number.returnPressed.connect(self.submit)
        self.error = QLabel("")
        self.error.setObjectName("error")
        ok = QPushButton("Done")
        ok.setObjectName("primary")
        ok.clicked.connect(self.submit)
        layout.addWidget(title)
        layout.addWidget(self.hint)
        layout.addWidget(self.number)
        layout.addWidget(self.error)
        layout.addWidget(ok)
        layout.addStretch(1)

    def prepare(self, total: int) -> None:
        self.total = total
        self.hint.setText(f"A number from 1 to {total}.")
        self.number.clear()
        self.error.clear()
        log_screen("PickAccountPage", f"opened, accounts {total}")
        self.number.setFocus()

    def submit(self) -> None:
        raw = self.number.text().strip()
        if not raw.isdigit():
            self.error.setText("enter an account number")
            return
        number = int(raw)
        if not 1 <= number <= self.total:
            self.error.setText(f"no account {number}")
            return
        log_screen("PickAccountPage", f"account selected {number}")
        self.window.account_page.apply_account(number)
        self.window.show_account_page()
