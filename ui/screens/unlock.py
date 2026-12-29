"""Unlock screen."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from walletcore import WalletFileError
from walletcore.runtime.journal import log_screen, log_screen_error

from ui.style import EDGE
from ui.chrome import clip_to_window
from ui.widgets.coin import TokenList
from ui.widgets.glass import GlassPopup, blur_pixmap
from ui.widgets.wallet_row import WalletRow

_FORM = 320
_GLASS_BLUR = 28
_LOGO = 112
_LOGO_PATH = Path(__file__).resolve().parents[1] / "assets" / "wallet.png"


def _wallet_logo(size: int, ratio: float = 1.0) -> QPixmap:
    source = QPixmap(str(_LOGO_PATH))
    pixels = max(1, int(size * ratio))
    if source.isNull():
        blank = QPixmap(pixels, pixels)
        blank.fill(Qt.transparent)
        blank.setDevicePixelRatio(ratio)
        return blank
    scaled = source.scaled(pixels, pixels, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    scaled.setDevicePixelRatio(ratio)
    return scaled


class _PreviewWallet:
    def __init__(self, accounts: int) -> None:
        self.name = "example"
        self.accounts = accounts
        self.id = "example"
        self.last_account = 1


def _wallet_preview(size: QSize) -> QPixmap:
    page = QWidget()
    page.resize(size)
    page.setObjectName("walletPreview")
    page.setAttribute(Qt.WA_StyledBackground, True)
    page.setStyleSheet("#walletPreview { background: #000000; }")
    layout = QVBoxLayout(page)
    layout.setContentsMargins(0, 16, 0, 16)
    layout.setSpacing(10)

    title = QLabel("Wallets")
    title.setObjectName("cardTitle")
    title.setContentsMargins(EDGE, 0, EDGE, 0)
    error = QLabel("")
    error.setObjectName("error")
    error.setContentsMargins(EDGE, 0, EDGE, 0)

    host = QWidget()
    rows = QVBoxLayout(host)
    rows.setContentsMargins(EDGE, 0, EDGE, 0)
    rows.setSpacing(0)
    card = TokenList()
    preview_accounts = (4, 1, 1, 1, 1, 1, 1)
    last = len(preview_accounts) - 1
    for index, accounts in enumerate(preview_accounts):
        wallet = _PreviewWallet(accounts)
        row = WalletRow(wallet, lambda *_: None, lambda *_: None, lambda *_: None)
        row.set_edge(first=index == 0, last=index == last)
        card.layout().addWidget(row)
    rows.addWidget(card)
    rows.addStretch(1)

    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(host)
    scroll.setObjectName("coinScroll")
    scroll.setFrameShape(QScrollArea.NoFrame)

    buttons = QHBoxLayout()
    buttons.setContentsMargins(EDGE, 4, EDGE, 4)
    buttons.setSpacing(12)
    buttons.addStretch(1)
    for text, kind in (
        ("Open", "listPrimary"),
        ("Open Monero", "listMonero"),
        ("Create", "listGhost"),
        ("Import", "listGhost"),
    ):
        button = QPushButton(text)
        button.setObjectName(kind)
        button.setCursor(Qt.PointingHandCursor)
        buttons.addWidget(button)
    buttons.addStretch(1)

    hint = QLabel("simple secure open-source")
    hint.setObjectName("walletHint")
    hint.setAlignment(Qt.AlignCenter)
    hint.setContentsMargins(EDGE, 0, EDGE, 0)

    layout.addWidget(title)
    layout.addWidget(error)
    layout.addWidget(scroll, 1)
    layout.addLayout(buttons)
    layout.addWidget(hint)

    page.setAttribute(Qt.WA_DontShowOnScreen, True)
    page.show()
    shot = page.grab()
    page.hide()
    page.deleteLater()
    return shot


class EyeButton(QPushButton):
    def __init__(self) -> None:
        super().__init__()
        self.shown = False
        self.setObjectName("eyeButton")
        self.setFixedSize(36, 36)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setToolTip("Show password")

    def set_shown(self, shown: bool) -> None:
        self.shown = shown
        self.setToolTip("Hide password" if shown else "Show password")
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor("#6e7684"), 1.6))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(QRectF(11.5, 14.1, 13.0, 7.8))
        painter.setBrush(QColor("#6e7684"))
        painter.drawEllipse(QRectF(16.05, 16.05, 3.9, 3.9))
        if not self.shown:
            painter.drawLine(11, 22, 25, 14)


class PasswordBox(QFrame):
    def __init__(self, placeholder: str) -> None:
        super().__init__()
        self.setObjectName("passwordBox")
        self.setAttribute(Qt.WA_StyledBackground, False)
        self.setFixedWidth(_FORM)
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 4, 6, 4)
        row.setSpacing(0)
        self.field = QLineEdit()
        self.field.setObjectName("unlockField")
        self.field.setEchoMode(QLineEdit.Password)
        self.field.setPlaceholderText(placeholder)
        self.field.installEventFilter(self)
        self.eye = EyeButton()
        self.eye.clicked.connect(self.toggle)
        row.addWidget(self.field, 1)
        row.addWidget(self.eye)

    def text(self) -> str:
        return self.field.text()

    def clear(self) -> None:
        self.field.clear()
        self.field.setEchoMode(QLineEdit.Password)
        self.eye.set_shown(False)

    def setFocus(self) -> None:
        self.field.setFocus()

    def toggle(self) -> None:
        hidden = self.field.echoMode() == QLineEdit.Password
        self.field.setEchoMode(QLineEdit.Normal if hidden else QLineEdit.Password)
        self.eye.set_shown(hidden)
        self.field.setFocus()

    def eventFilter(self, obj, event) -> bool:
        if obj is self.field and event.type() in (QEvent.FocusIn, QEvent.FocusOut):
            self.setProperty("focus", self.field.hasFocus())
            self.update()
        return super().eventFilter(obj, event)

    def paintEvent(self, _event) -> None:
        focused = bool(self.property("focus"))
        stroke = 1.75 if focused else 1.15
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(stroke / 2, stroke / 2, -stroke / 2, -stroke / 2)
        pen = QPen(QColor("#3e88f7"))
        pen.setWidthF(stroke)
        pen.setJoinStyle(Qt.RoundJoin)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.setBrush(QColor(8, 8, 8, 210))
        painter.drawRoundedRect(rect, 8, 8)


class ResetPrompt(GlassPopup):
    def __init__(self, window, on_yes) -> None:
        super().__init__(window, "resetCard")
        self.window = window
        self._on_yes = on_yes
        body = QVBoxLayout(self.content)
        body.setContentsMargins(22, 22, 22, 18)
        body.setSpacing(16)
        text = QLabel(
            "The wallet cannot be opened without the password. "
            "Do you want to create a new one?"
        )
        text.setObjectName("resetText")
        text.setWordWrap(True)
        text.setAlignment(Qt.AlignCenter)
        buttons = QHBoxLayout()
        buttons.setSpacing(12)
        no = QPushButton("No")
        no.setObjectName("listGhost")
        no.setCursor(Qt.PointingHandCursor)
        no.clicked.connect(self.hide)
        yes = QPushButton("Yes")
        yes.setObjectName("listGhost")
        yes.setCursor(Qt.PointingHandCursor)
        yes.clicked.connect(self._yes)
        buttons.addWidget(no, 1)
        buttons.addWidget(yes, 1)
        body.addWidget(text)
        body.addLayout(buttons)
        self.setFixedWidth(400)

    def open_centered(self) -> None:
        self.place_centered(self.window)
        self.show()

    def place(self) -> None:
        if self.isVisible():
            self.open_centered()

    def _yes(self) -> None:
        self.hide()
        self._on_yes()


class UnlockPage(QWidget):
    def __init__(self, window) -> None:
        super().__init__()
        self.window = window
        self.setObjectName("unlockPage")
        self._glass = QPixmap()
        self._glass_size = QSize()
        self._prompt = ResetPrompt(window, self._reset_wallet)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 0, 24, 0)
        outer.setSpacing(0)

        self.logo = QLabel()
        self.logo.setObjectName("unlockLogo")
        self.logo.setAlignment(Qt.AlignCenter)
        self.logo.setFixedSize(_LOGO, _LOGO)
        self.logo.setPixmap(_wallet_logo(_LOGO, self.devicePixelRatioF()))

        self.hint = QLabel("")
        self.hint.setObjectName("unlockHint")
        self.hint.setAlignment(Qt.AlignCenter)
        self.hint.setWordWrap(True)
        self.hint.setFixedWidth(_FORM)

        self.password = PasswordBox("Enter your password")
        self.password.field.returnPressed.connect(self.submit)
        self.again = PasswordBox("Enter your password again")
        self.again.field.returnPressed.connect(self.submit)
        self.error = QLabel("")
        self.error.setObjectName("error")
        self.error.setAlignment(Qt.AlignCenter)
        self.error.setWordWrap(True)
        self.error.setFixedWidth(_FORM)
        self.error.hide()

        self.button = QPushButton("Unlock")
        self.button.setObjectName("unlockButton")
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.setFixedSize(_FORM, 44)
        self.button.clicked.connect(self.submit)

        self.forgot = QPushButton("Forgot password?")
        self.forgot.setObjectName("forgotLink")
        self.forgot.setCursor(Qt.PointingHandCursor)
        self.forgot.clicked.connect(self._ask_reset)

        top = QWidget()
        top.setObjectName("unlockTop")
        top_layout = QVBoxLayout(top)
        top_layout.setContentsMargins(0, 0, 0, 18)
        top_layout.setSpacing(10)
        top_layout.addStretch(1)
        top_layout.addWidget(self.logo, alignment=Qt.AlignHCenter)
        top_layout.addWidget(self.hint, alignment=Qt.AlignHCenter)

        bottom = QWidget()
        bottom.setObjectName("unlockBottom")
        bottom_layout = QVBoxLayout(bottom)
        bottom_layout.setContentsMargins(0, 6, 0, 0)
        bottom_layout.setSpacing(8)
        bottom_layout.addWidget(self.again, alignment=Qt.AlignHCenter)
        bottom_layout.addWidget(self.error, alignment=Qt.AlignHCenter)
        bottom_layout.addWidget(self.button, alignment=Qt.AlignHCenter)
        bottom_layout.addWidget(self.forgot, alignment=Qt.AlignHCenter)
        bottom_layout.addStretch(1)

        outer.addWidget(top, 1)
        outer.addWidget(self.password, 0, Qt.AlignHCenter)
        outer.addWidget(bottom, 1)

    def refresh_glass(self) -> None:
        if self.width() < 2 or self.height() < 2:
            return
        if self._glass_size == self.size() and not self._glass.isNull():
            return
        shot = _wallet_preview(self.size())
        self._glass = blur_pixmap(shot, _GLASS_BLUR)
        self._glass_size = self.size()
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        # Clip so the fill does not square off the rounded window.
        clip_to_window(painter, self)
        painter.fillRect(self.rect(), QColor("#000000"))
        if not self._glass.isNull():
            painter.drawPixmap(0, 0, self._glass)
            painter.fillRect(self.rect(), QColor(0, 0, 0, 120))
        painter.setClipping(False)
        super().paintEvent(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.logo.setPixmap(_wallet_logo(_LOGO, self.devicePixelRatioF()))
        self.refresh_glass()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.refresh_glass()

    def place_prompt(self) -> None:
        self._prompt.place()

    def prepare(self) -> None:
        self._prompt.hide()
        fresh = not self.window.core.file_exists()
        self.again.setVisible(fresh)
        self.forgot.setVisible(not fresh)
        self.password.clear()
        self.again.clear()
        if fresh:
            self.hint.setText("Repeat the password in the second field.")
            self.hint.show()
            self.button.setText("Continue")
            log_screen("UnlockScreen", "new file")
        else:
            self.hint.clear()
            self.hint.hide()
            self.button.setText("Unlock")
            log_screen("UnlockScreen", "file already exists")
        self.error.clear()
        self.error.hide()
        self.refresh_glass()
        self.password.setFocus()

    def submit(self) -> None:
        secret = self.password.text()
        try:
            if not self.window.core.file_exists():
                again = self.again.text()
                if secret == "" or again == "":
                    self._error("password is empty")
                    return
                if secret != again:
                    self._error("passwords do not match")
                    return
                log_screen("UnlockScreen", "creating file, password not written to log")
                self.window.core.create_file(secret)
            else:
                if secret == "":
                    self._error("password is empty")
                    return
                log_screen("UnlockScreen", "opening file")
                self.window.core.open_file(secret)
        except WalletFileError as err:
            self._error(str(err))
            return
        self.password.clear()
        self.again.clear()
        log_screen("UnlockScreen", "password accepted, opening list")
        self.window.show_list()

    def _ask_reset(self) -> None:
        self._prompt.open_centered()

    def _reset_wallet(self) -> None:
        try:
            self.window.core.park_wallet()
        except WalletFileError as err:
            self._error(str(err))
            return
        log_screen("UnlockScreen", "old file moved to trash")
        self.prepare()

    def _error(self, text: str) -> None:
        log_screen_error("UnlockScreen", f"showing error: {text}")
        self.error.setText(text)
        self.error.show()
