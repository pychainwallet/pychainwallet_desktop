"""Create, import, or rename a wallet."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from walletcore import WalletFileError, WalletServiceError
from walletcore.runtime.journal import log_screen, log_screen_error

from ui.style import EDGE


class EditPage(QWidget):
    def __init__(self, window) -> None:
        super().__init__()
        self.window = window
        self.mode = "create"
        self.wallet_id: str | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(EDGE, 16, EDGE, 16)
        layout.setSpacing(8)
        self.title = QLabel("")
        self.title.setObjectName("cardTitle")
        self.title.setAlignment(Qt.AlignCenter)
        name_label = QLabel("name")
        name_label.setObjectName("fieldLabel")
        self.name = QLineEdit()
        self.name.setObjectName("sendField")
        self.name.setPlaceholderText("wallet name")
        phrase_label = QLabel("phrase")
        phrase_label.setObjectName("fieldLabel")
        self.phrase_label = phrase_label
        self.phrase = QPlainTextEdit()
        self.phrase.setObjectName("sendField")
        self.phrase.setPlaceholderText("12 words, separated by spaces")
        self.phrase.setFixedHeight(96)
        created_label = QLabel("created")
        created_label.setObjectName("fieldLabel")
        self.created_label = created_label
        self.created = QLineEdit()
        self.created.setObjectName("sendField")
        self.created.setPlaceholderText("DD.MM.YYYY")
        self.ok = QPushButton("Create")
        self.ok.setObjectName("listPrimary")
        self.ok.setCursor(Qt.PointingHandCursor)
        self.ok.clicked.connect(self.submit)
        self.name.returnPressed.connect(self.submit)
        self.created.returnPressed.connect(self.submit)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 4, 0, 4)
        buttons.setSpacing(12)
        buttons.addStretch(1)
        buttons.addWidget(self.ok)
        buttons.addStretch(1)
        layout.addWidget(self.title)
        layout.addWidget(name_label)
        layout.addWidget(self.name)
        layout.addWidget(self.phrase_label)
        layout.addWidget(self.phrase)
        layout.addWidget(self.created_label)
        layout.addWidget(self.created)
        layout.addLayout(buttons)
        layout.addStretch(1)

    def prepare(self, mode: str, wallet_id: str | None = None) -> None:
        self.mode = mode
        self.wallet_id = wallet_id
        titles = {"create": "New wallet", "import": "Import phrase", "rename": "New name"}
        buttons = {"create": "Create", "import": "Import", "rename": "Save"}
        self.title.setText(titles[mode])
        self.ok.setText(buttons[mode])
        importing = mode == "import"
        self.phrase_label.setVisible(importing)
        self.phrase.setVisible(importing)
        self.created_label.setVisible(importing)
        self.created.setVisible(importing)
        self.name.clear()
        self.phrase.clear()
        self.created.clear()
        log_screen("EditPage", f"opened, mode={mode}")
        self.name.setFocus()

    def submit(self) -> None:
        name = self.name.text()
        try:
            if self.mode == "rename":
                self._rename(name)
            elif self.mode == "create":
                self._create(name)
            else:
                self._import(name)
        except WalletFileError as err:
            self._error(f"Wallet file: {err}")
        except WalletServiceError as err:
            self._error(str(err))

    def _create(self, name: str) -> None:
        log_screen("EditPage", "→ core.create_wallet()")
        phrase, wallet_id = self.window.core.create_wallet(name)
        log_screen("EditPage", "phrase created, opening PhrasePage")
        self.window.show_phrase(phrase, wallet_id)

    def _import(self, name: str) -> None:
        log_screen("EditPage", "→ core.import_wallet()")
        wallet_id = self.window.core.import_wallet(name, self.phrase.toPlainText(), self.created.text())
        self.phrase.clear()
        log_screen("EditPage", f"import done, AccountPage wallet={wallet_id}")
        self.window.show_account(wallet_id, 1)

    def _rename(self, name: str) -> None:
        if self.wallet_id is None:
            raise WalletServiceError("no such wallet")
        log_screen("EditPage", "→ core.rename_wallet()")
        self.window.core.rename_wallet(self.wallet_id, name)
        log_screen("EditPage", "name saved, returning to list")
        self.window.show_list()

    def _error(self, text: str) -> None:
        log_screen_error("EditPage", f"showing error: {text}")
        self.window.show_alert(text, 5000)
