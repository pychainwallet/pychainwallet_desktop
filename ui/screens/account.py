"""Account screen."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from walletcore import Holding, WalletFileError, WalletServiceError
from walletcore.runtime.journal import log_screen, log_screen_error

from ui.fonts import UI_FAMILY
from ui.style import EDGE
from ui.widgets.chart import ShimmerBox
from ui.widgets.coin import AddTokenButton, CoinRow, TokenList
from ui.widgets.copy import PENDING, CopyValue, copyable_amount
from ui.widgets.glass import GlassPopup

_MENU_BODY = 300
_DEFAULT_KEYS = ("btc", "eth", "usdt", "trx", "usdt-trx")


class AccountSwitch(QPushButton):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("accountSwitch")
        self.setCursor(Qt.PointingHandCursor)
        self.setFlat(True)
        self._label = "Account 1"
        self._hover = False
        font = QFont(UI_FAMILY)
        font.setPixelSize(14)
        font.setWeight(QFont.DemiBold)
        self.setFont(font)
        self.setFixedHeight(28)

    def set_account(self, number: int) -> None:
        self._label = f"Account {number}"
        self.updateGeometry()
        self.update()

    def sizeHint(self) -> QSize:
        text_width = QFontMetrics(self.font()).horizontalAdvance(self._label)
        return QSize(EDGE + text_width + 8 + 12 + 16, 28)

    def enterEvent(self, event) -> None:
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        color = QColor("#e0e2ea") if self._hover else QColor("#c0c7d4")
        painter.setPen(color)
        painter.setFont(self.font())
        text_width = painter.fontMetrics().horizontalAdvance(self._label)
        painter.drawText(
            QRectF(EDGE, 0, text_width + 2, self.height()),
            Qt.AlignVCenter | Qt.AlignLeft,
            self._label,
        )
        pen = QPen(color)
        pen.setWidthF(1.6)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        cx = EDGE + text_width + 12
        cy = self.height() / 2
        painter.drawLine(int(cx - 5), int(cy - 2), int(cx), int(cy + 3))
        painter.drawLine(int(cx), int(cy + 3), int(cx + 5), int(cy - 2))


class AccountChoice(QWidget):
    def __init__(self, number: int, total: str, on_pick, on_copy) -> None:
        super().__init__()
        self.number = number
        self._on_pick = on_pick
        self.setObjectName("accountChoice")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(44)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 14, 0)
        name = QLabel(f"Account {number}")
        name.setObjectName("accountChoiceName")
        name.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        balance = CopyValue(total, on_copy, "accountChoiceTotal")
        balance.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        layout.addWidget(name)
        layout.addStretch(1)
        layout.addWidget(balance)

    def enterEvent(self, event) -> None:
        self.setProperty("hover", "true")
        self.style().unpolish(self)
        self.style().polish(self)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.setProperty("hover", "false")
        self.style().unpolish(self)
        self.style().polish(self)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._on_pick(self.number)
        super().mousePressEvent(event)


class AccountMenu(GlassPopup):
    def __init__(self, parent) -> None:
        super().__init__(parent, "accountMenu")
        outer = QHBoxLayout(self.content)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(0)
        self._body = QWidget()
        self._body.setObjectName("accountMenuBody")
        self._body.setAttribute(Qt.WA_StyledBackground, True)
        self._body.setFixedWidth(_MENU_BODY)
        self._layout = QVBoxLayout(self._body)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(4)
        outer.addStretch(1)
        outer.addWidget(self._body)
        outer.addStretch(1)

    def fill(self, rows: list[tuple[int, str]], on_pick, on_add, on_copy) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            child = item.layout()
            if child is not None:
                while child.count():
                    nested = child.takeAt(0)
                    nested_widget = nested.widget()
                    if nested_widget is not None:
                        nested_widget.deleteLater()
        for number, total in rows:
            self._layout.addWidget(AccountChoice(number, total, on_pick, on_copy))
        add = QPushButton("Add account  +")
        add.setObjectName("accountAdd")
        add.setCursor(Qt.PointingHandCursor)
        add.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        add.clicked.connect(on_add)
        self._layout.addWidget(add, alignment=Qt.AlignHCenter)
        self.adjustSize()
        self._apply_round()


class CoinMenu(GlassPopup):
    def __init__(self, parent) -> None:
        super().__init__(parent, "coinMenu")
        self._layout = QVBoxLayout(self.content)
        self._layout.setContentsMargins(8, 8, 8, 8)
        self._layout.setSpacing(4)
        self.setFixedWidth(240)

    def fill(self, on_delete, on_top) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for text, slot in (
            ("Hide token", on_delete),
            ("Move to top of list", on_top),
        ):
            button = QPushButton(text)
            button.setObjectName("coinAction")
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(slot)
            self._layout.addWidget(button)
        self.adjustSize()
        self._apply_round()


class AccountPage(QWidget):
    def __init__(self, window) -> None:
        super().__init__()
        self.window = window
        self.wallet_id: str | None = None
        self.account_number = 1
        self.rows: list[Holding] = []
        self._raw: dict[str, tuple[str, str]] = {}
        self._items: dict[str, CoinRow] = {}
        self._listener = self._on_portfolio
        self._watching = False
        self._menu: AccountMenu | None = None
        self._coin_menu: CoinMenu | None = None
        self._menu_row: Holding | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 16, 0, 16)
        layout.setSpacing(8)

        self.wallet_name = QLabel("")
        self.wallet_name.setObjectName("accountWalletName")
        self.wallet_name.setTextFormat(Qt.PlainText)
        self.wallet_name.setContentsMargins(EDGE, 0, EDGE, 0)
        name_font = QFont(UI_FAMILY)
        name_font.setPixelSize(22)
        name_font.setWeight(QFont.DemiBold)
        self.wallet_name.setFont(name_font)
        self.account_switch = AccountSwitch()
        self.account_switch.clicked.connect(self.toggle_menu)

        rule_row = QHBoxLayout()
        rule_row.setContentsMargins(EDGE, 0, EDGE, 0)
        self.rule = QFrame()
        self.rule.setObjectName("accountRule")
        self.rule.setFrameShape(QFrame.HLine)
        self.rule.setFixedHeight(1)
        rule_row.addWidget(self.rule)

        self.total_host = QWidget()
        total_row = QHBoxLayout(self.total_host)
        total_row.setContentsMargins(EDGE, 8, EDGE, 8)
        self.total = CopyValue("...", self._copy_balance, "accountTotal")
        self.total.setAlignment(Qt.AlignCenter)
        total_font = QFont(UI_FAMILY)
        total_font.setPixelSize(40)
        total_font.setWeight(QFont.Bold)
        self.total.setFont(total_font)
        self.total_shimmer = ShimmerBox(height=40, width=188, radius=8)
        total_row.addStretch(1)
        total_row.addWidget(self.total)
        total_row.addWidget(self.total_shimmer)
        total_row.addStretch(1)
        self._set_total("...")

        self.error = QLabel("")
        self.error.setObjectName("error")
        self.error.setContentsMargins(EDGE, 0, EDGE, 0)
        self.error.hide()

        self.list_host = QWidget()
        host_layout = QVBoxLayout(self.list_host)
        host_layout.setContentsMargins(EDGE, 0, EDGE, 0)
        host_layout.setSpacing(0)
        self.token_list = TokenList()
        self.list_layout = self.token_list.layout()
        host_layout.addWidget(self.token_list)
        host_layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.list_host)
        scroll.setObjectName("coinScroll")
        scroll.setFrameShape(QScrollArea.NoFrame)

        layout.addWidget(self.wallet_name)
        layout.addWidget(self.account_switch, alignment=Qt.AlignLeft)
        layout.addLayout(rule_row)
        plus_row = QHBoxLayout()
        plus_row.setContentsMargins(EDGE, 0, EDGE, 0)
        plus_row.setSpacing(8)
        self.tokens_caption = QLabel("TOKENS")
        self.tokens_caption.setObjectName("tokensCaption")
        caption_font = QFont(UI_FAMILY)
        caption_font.setPixelSize(12)
        caption_font.setWeight(QFont.DemiBold)
        caption_font.setLetterSpacing(QFont.AbsoluteSpacing, 0.4)
        self.tokens_caption.setFont(caption_font)
        plus_row.addWidget(self.tokens_caption, 0, Qt.AlignVCenter)
        plus_row.addStretch(1)
        self.add_plus = AddTokenButton()
        self.add_plus.clicked.connect(self.add_token)
        plus_row.addWidget(self.add_plus)

        layout.addWidget(self.total_host)
        layout.addLayout(plus_row)
        layout.addWidget(self.error)
        layout.addWidget(scroll, 1)

        self._selected_key: str | None = None

    def _set_error(self, text: str) -> None:
        if text:
            log_screen_error("AccountPage", f"showing error: {text}")
        self.error.setObjectName("error")
        self.error.setText(text)
        self.error.setVisible(bool(text))
        self.error.style().unpolish(self.error)
        self.error.style().polish(self.error)

    def open_wallet(self, wallet_id: str, account_number: int) -> None:
        self.wallet_id = wallet_id
        self.account_number = account_number
        if not self._watching:
            self.window.core.ctx.portfolio.watch(self._listener)
            self._watching = True
        log_screen("AccountPage", f"opened, wallet={wallet_id}, account={account_number}")
        self.reload()

    def reload(self) -> None:
        try:
            log_screen("AccountPage", "→ core.open_account()")
            view = self.window.core.open_account(self.wallet_id, self.account_number)
        except (WalletFileError, WalletServiceError) as err:
            self._set_error(str(err))
            return
        self._set_error("")
        self.wallet_id = view.wallet_id
        self.account_number = view.account_number
        self.rows = view.rows
        self.wallet_name.setText(view.name)
        self.account_switch.set_account(view.account_number)
        self._set_total(view.total_usd)
        self._raw = dict(view.amounts)
        self._rebuild_rows()
        log_screen("AccountPage", "account opened, daemon already syncing")

    def _rebuild_rows(self) -> None:
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._items = {}
        last = len(self.rows) - 1
        for index, row in enumerate(self.rows):
            widget = CoinRow(
                row,
                self.window.core.public_address(row),
                self._open_row,
                self._copy_address,
                self._open_coin_menu,
                self._copy_balance,
            )
            widget.set_edge(first=index == 0, last=index == last)
            usd, native = self._raw.get(row.key, ("...", "..."))
            widget.set_amounts(usd, native)
            self.list_layout.addWidget(widget)
            self._items[row.key] = widget
        self.token_list.setVisible(bool(self.rows))
        if self.rows:
            self._selected_key = self.rows[0].key

    def _on_portfolio(self) -> None:
        if not self.isVisible() or not self.rows:
            return
        try:
            self._raw = self.window.core.amounts_for(self.rows)
            for row in self.rows:
                item = self._items.get(row.key)
                if item is None:
                    continue
                usd, native = self._raw[row.key]
                item.set_amounts(usd, native)
                item.set_address(self.window.core.public_address(row))
            self._set_total(self.window.core.account_total(self.wallet_id, self.account_number))
        except (WalletFileError, WalletServiceError):
            return
        except Exception as err:
            log_screen_error("AccountPage", f"balance did not update: {type(err).__name__}")
            return
        if self._menu is not None and self._menu.isVisible():
            self._fill_menu()

    def _set_total(self, text: str) -> None:
        pending = text in PENDING
        self.total.set_value("" if pending else text)
        self.total.setVisible(not pending)
        self.total_shimmer.setVisible(pending)

    def _copy_address(self, address: str) -> None:
        if self.window.core.ctx.copy_text(address):
            log_screen("AccountPage", "address copied")
            self.window.show_alert("Address copied")
            return
        self._set_error("Clipboard did not accept the text")

    def _copy_balance(self, text: str) -> None:
        if not copyable_amount(text):
            return
        if self.window.core.ctx.copy_text(text):
            log_screen("AccountPage", "balance copied")
            self.window.show_alert("Balance copied")
            return
        self._set_error("Clipboard did not accept the text")

    def _open_row(self, row: Holding) -> None:
        self._selected_key = row.key
        usd, native = self._raw.get(row.key, ("...", "..."))
        shown = usd if usd == native else f"{usd} {native}"
        log_screen("AccountPage", f"row {row.symbol} → AssetPage")
        self.window.show_asset(row, shown, self.wallet_id, self.account_number)

    def toggle_menu(self) -> None:
        if self._menu is not None and self._menu.isVisible():
            self._menu.close()
            return
        if self._menu is None:
            self._menu = AccountMenu(self.window)
        self._fill_menu()
        if self.token_list.isVisible() and self.token_list.width() > 0:
            origin = self.token_list.mapToGlobal(QPoint(0, 0))
            width = self.token_list.width()
            left = origin.x()
        else:
            width = max(280, self.window.width() - 2 * EDGE)
            left = self.window.mapToGlobal(QPoint(EDGE, 0)).x()
        self._menu.setFixedWidth(width)
        self._menu.adjustSize()
        top = self.account_switch.mapToGlobal(QPoint(0, self.account_switch.height() + 4)).y()
        self._menu.prepare_glass(self.window, QPoint(left, top))
        self._menu.move(left, top)
        self._menu.show()

    def _fill_menu(self) -> None:
        try:
            rows = self.window.core.account_totals(self.wallet_id)
        except (WalletFileError, WalletServiceError) as err:
            self._set_error(str(err))
            return
        self._menu.fill(rows, self._pick_from_menu, self._add_from_menu, self._copy_balance)

    def _pick_from_menu(self, number: int) -> None:
        if self._menu is not None:
            self._menu.close()
        self.apply_account(number)

    def _add_from_menu(self) -> None:
        if self._menu is not None:
            self._menu.close()
        self.new_account()

    def new_account(self) -> None:
        log_screen("AccountPage", "→ core.add_account()")
        try:
            _name, total = self.window.core.add_account(self.wallet_id)
        except (WalletFileError, WalletServiceError) as err:
            self._set_error(str(err))
            return
        self.account_number = total
        self.reload()

    def apply_account(self, number: int) -> None:
        if number == self.account_number:
            return
        try:
            self.window.core.store_last_account(self.wallet_id, number)
        except (WalletFileError, WalletServiceError) as err:
            self._set_error(str(err))
            return
        self.account_number = number
        self.reload()

    def add_token(self) -> None:
        self.window.show_add_token(self.wallet_id, self.account_number)

    def _open_coin_menu(self, row: Holding, anchor: QWidget) -> None:
        self._selected_key = row.key
        self._menu_row = row
        if self._coin_menu is None:
            self._coin_menu = CoinMenu(self.window)
        self._coin_menu.fill(self._delete_from_menu, self._top_from_menu)
        self._coin_menu.adjustSize()
        below = anchor.mapToGlobal(QPoint(anchor.width() - self._coin_menu.width(), anchor.height() + 4))
        left_limit = self.window.mapToGlobal(QPoint(EDGE, 0)).x()
        right_limit = self.window.mapToGlobal(QPoint(self.window.width() - EDGE, 0)).x()
        x = min(max(below.x(), left_limit), right_limit - self._coin_menu.width())
        pos = QPoint(x, below.y())
        self._coin_menu.prepare_glass(self.window, pos)
        self._coin_menu.move(pos)
        self._coin_menu.show()

    def _delete_from_menu(self) -> None:
        if self._coin_menu is not None:
            self._coin_menu.close()
        row = self._menu_row
        if row is None:
            return
        if row.key in _DEFAULT_KEYS:
            self.window.show_alert("This token cannot be hidden", 5000)
            return
        log_screen("AccountPage", f"hide {row.symbol}")
        try:
            self.window.core.remove_token(self.wallet_id, self.account_number, row.key)
        except (WalletFileError, WalletServiceError) as err:
            self._set_error(str(err))
            return
        self.reload()

    def _top_from_menu(self) -> None:
        if self._coin_menu is not None:
            self._coin_menu.close()
        row = self._menu_row
        if row is None:
            return
        log_screen("AccountPage", f"move to top {row.symbol}")
        try:
            self.window.core.move_token_top(self.wallet_id, self.account_number, row.key)
        except (WalletFileError, WalletServiceError) as err:
            self._set_error(str(err))
            return
        self.reload()


