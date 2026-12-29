"""Show a new phrase once. It is not logged."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from walletcore.runtime.journal import log_screen

from ui.style import EDGE


class PhrasePage(QWidget):
    def __init__(self, window) -> None:
        super().__init__()
        self.window = window
        self.phrase = ""
        self.wallet_id = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(EDGE, 16, EDGE, 16)
        layout.setSpacing(8)
        title = QLabel("Write down the phrase")
        title.setObjectName("cardTitle")
        title.setAlignment(Qt.AlignCenter)
        hint = QLabel("It is already in the wallet file. Keep a copy of your own as well.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        hint.setAlignment(Qt.AlignCenter)
        self.words = QLabel("")
        self.words.setObjectName("phrase")
        self.words.setWordWrap(True)
        self.words.setAlignment(Qt.AlignCenter)
        self.words.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        ok = QPushButton("Open wallet")
        ok.setObjectName("listPrimary")
        ok.setCursor(Qt.PointingHandCursor)
        ok.clicked.connect(self.open_wallet)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 4, 0, 4)
        buttons.addStretch(1)
        buttons.addWidget(ok)
        buttons.addStretch(1)
        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addWidget(self.words)
        layout.addLayout(buttons)
        layout.addStretch(1)

    def show_phrase(self, phrase: str, wallet_id: str) -> None:
        self.phrase = phrase
        self.wallet_id = wallet_id
        self.words.setText(phrase)
        log_screen("PhrasePage", f"opened, wallet={wallet_id}")

    def open_wallet(self) -> None:
        self.words.clear()
        self.phrase = ""
        log_screen("PhrasePage", f"→ AccountPage wallet={self.wallet_id}")
        self.window.show_account(self.wallet_id, 1)
