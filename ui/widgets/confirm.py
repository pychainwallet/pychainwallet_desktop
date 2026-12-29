"""Confirm popup."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from ui.widgets.glass import GlassPopup


class ConfirmPopup(GlassPopup):
    """Centered confirm. Outside click, Escape, and No cancel."""

    def __init__(self, window) -> None:
        super().__init__(window, "resetCard")
        self.window = window
        self._on_yes = None
        body = QVBoxLayout(self.content)
        body.setContentsMargins(22, 22, 22, 18)
        body.setSpacing(16)
        self.question = QLabel("")
        self.question.setObjectName("resetText")
        self.question.setTextFormat(Qt.PlainText)
        self.question.setWordWrap(True)
        self.question.setAlignment(Qt.AlignCenter)
        self.no = QPushButton("No")
        self.no.setObjectName("listGhost")
        self.no.setCursor(Qt.PointingHandCursor)
        self.no.clicked.connect(self.close)
        self.yes = QPushButton("Yes")
        self.yes.setObjectName("listDanger")
        self.yes.setCursor(Qt.PointingHandCursor)
        self.yes.clicked.connect(self._yes)
        buttons = QHBoxLayout()
        buttons.setSpacing(12)
        buttons.addWidget(self.no, 1)
        buttons.addWidget(self.yes, 1)
        body.addWidget(self.question)
        body.addLayout(buttons)
        self.setFixedWidth(400)

    def ask(self, question: str, yes: str, on_yes) -> None:
        self.question.setText(question)
        self.yes.setText(yes)
        self._on_yes = on_yes
        # Qt.Popup opened on this click would close on button release.
        QTimer.singleShot(0, self._open)

    def _open(self) -> None:
        self.place_centered(self.window)
        self.show()
        self.no.setFocus()

    def _yes(self) -> None:
        action, self._on_yes = self._on_yes, None
        self.close()
        if action is not None:
            action()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)
