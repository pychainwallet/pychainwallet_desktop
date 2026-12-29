"""Asset detail screen."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, QUrl
from PySide6.QtGui import QDesktopServices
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

from walletcore import Holding
from walletcore.runtime.journal import log_screen, log_screen_error

from ui.catalog import asset_name, asset_subtitle
from ui.style import EDGE
from ui.widgets.chart import PriceChart, ShimmerBox
from ui.widgets.coin import coin_icon
from ui.widgets.copy import CopyValue, copyable_amount
from ui.widgets.glass import GlassPopup
from ui.widgets.qr import QrView

_ICON = 36
_PERIODS = (("1D", 1), ("1W", 7), ("1M", 30), ("1Y", 365))


def _wrap_address(address: str) -> str:
    if len(address) <= 42:
        return address
    parts = [address[index:index + 42] for index in range(0, len(address), 42)]
    return "\n".join(parts)


class ReceivePopup(GlassPopup):
    def __init__(self, parent) -> None:
        super().__init__(parent, "receivePopup")
        self.setFixedWidth(420)
        layout = QVBoxLayout(self.content)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)
        self.warn = QLabel("")
        self.warn.setObjectName("receiveWarn")
        self.warn.setTextFormat(Qt.PlainText)
        self.warn.setWordWrap(True)
        self.qr = QrView()
        self.qr.setFixedSize(220, 220)
        self.address = QLabel("")
        self.address.setObjectName("receiveAddress")
        self.address.setWordWrap(True)
        self.address.setAlignment(Qt.AlignCenter)
        self.copy = QPushButton("Copy")
        self.copy.setObjectName("listPrimary")
        self.copy.setCursor(Qt.PointingHandCursor)
        self.copy.clicked.connect(self._copy)
        self._on_copy = None
        layout.addWidget(self.warn)
        layout.addWidget(self.qr, alignment=Qt.AlignCenter)
        layout.addWidget(self.address)
        layout.addWidget(self.copy)

    def show_coin(self, symbol: str, address: str, on_copy) -> None:
        self.warn.setText(
            f"Send only {symbol} to this address. Other coins may be lost."
        )
        self.qr.show_address(address)
        self.address.setText(_wrap_address(address))
        self._on_copy = on_copy
        self.adjustSize()
        self._apply_round()

    def _copy(self) -> None:
        if self._on_copy is not None:
            self._on_copy()


class CopyLabel(QLabel):
    """Address label; click copies."""

    def __init__(self, on_copy, object_name: str = "assetFullAddress") -> None:
        super().__init__("")
        self.setTextFormat(Qt.PlainText)
        self._address = ""
        self._on_copy = on_copy
        self.setObjectName(object_name)
        self.setCursor(Qt.PointingHandCursor)
        self.setWordWrap(True)
        self.setTextInteractionFlags(Qt.NoTextInteraction)

    def set_address(self, address: str, text: str | None = None) -> None:
        self._address = address or ""
        self.setText(text if text is not None else self._address)
        self.setVisible(bool(self.text()))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._address:
            self._on_copy(self._address)
            event.accept()
            return
        super().mousePressEvent(event)


class TxCard(QWidget):
    def __init__(self, item: dict, on_copy, on_copy_balance) -> None:
        super().__init__()
        self.setObjectName("txCard")
        self.setAttribute(Qt.WA_StyledBackground, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 8, 4, 8)
        names = QVBoxLayout()
        names.setContentsMargins(0, 0, 0, 0)
        names.setSpacing(2)
        failed = not item.get("ok", True)
        text = item.get("title") or ""
        title = QLabel(f"{text} · failed" if failed else text)
        title.setTextFormat(Qt.PlainText)
        title.setObjectName("txFailed" if failed else "txTitle")
        copy = item.get("copy") or ""
        subtitle = CopyLabel(on_copy, "txSubtitle")
        subtitle.set_address(copy, item.get("subtitle") or "")
        if not copy:
            subtitle.setCursor(Qt.ArrowCursor)
        names.addWidget(title)
        names.addWidget(subtitle)

        style = "txVoid" if failed else "txIn" if item.get("incoming") else "txOut"
        amount = CopyValue(item.get("amount") or "", on_copy_balance, style)
        amount.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        layout.addLayout(names, 1)
        layout.addWidget(amount)


class BranchPanel(QFrame):
    """Bitcoin receive and change addresses."""

    def __init__(self, on_copy, on_copy_balance) -> None:
        super().__init__()
        self._on_copy = on_copy
        self._on_copy_balance = on_copy_balance
        self.setObjectName("branchBox")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(14, 12, 14, 12)
        self._layout.setSpacing(6)

    def set_items(self, items: list[dict]) -> None:
        while self._layout.count():
            taken = self._layout.takeAt(0)
            widget = taken.widget()
            if widget is not None:
                widget.deleteLater()
        last_role = None
        for item in items:
            role = item.get("role") or ""
            if role != last_role:
                title = QLabel(role)
                title.setObjectName("branchRole")
                self._layout.addWidget(title)
                last_role = role
            row = QWidget()
            row.setObjectName("branchRow")
            row.setAttribute(Qt.WA_StyledBackground, True)
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 2, 0, 2)
            line.setSpacing(10)
            path = QLabel(item.get("path") or "")
            path.setObjectName("branchPath")
            path.setFixedWidth(148)
            address = CopyLabel(self._on_copy, "branchAddress")
            address.set_address(item.get("address") or "")
            amount = CopyValue(item.get("amount") or "", self._on_copy_balance, "branchAmount")
            amount.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            line.addWidget(path)
            line.addWidget(address, 1)
            line.addWidget(amount)
            self._layout.addWidget(row)
        self.setVisible(bool(items))


class AssetPage(QWidget):
    def __init__(self, window) -> None:
        super().__init__()
        self.window = window
        self.row: Holding | None = None
        self.wallet_id = ""
        self.account_number = 1
        self._fallback: str | None = None
        self._shown = None
        self._days = 7
        self._listener = self._on_portfolio
        self._watching = False
        self._receive: ReceivePopup | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 16, 0, 16)
        root.setSpacing(10)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(page)
        scroll.setObjectName("coinScroll")
        scroll.setFrameShape(QScrollArea.NoFrame)
        outer.addWidget(scroll)

        head = QHBoxLayout()
        head.setContentsMargins(EDGE, 0, EDGE, 0)
        self.icon = QLabel()
        self.icon.setFixedSize(_ICON, _ICON)
        titles = QVBoxLayout()
        titles.setContentsMargins(0, 0, 0, 0)
        titles.setSpacing(2)
        self.title = QLabel("")
        self.title.setObjectName("assetTitle")
        self.title.setTextFormat(Qt.PlainText)
        self.subtitle = QLabel("")
        self.subtitle.setObjectName("assetSubtitle")
        self.subtitle.setTextFormat(Qt.PlainText)
        titles.addWidget(self.title)
        titles.addWidget(self.subtitle)
        quotes = QVBoxLayout()
        quotes.setContentsMargins(0, 0, 0, 0)
        quotes.setSpacing(2)
        self.price = QLabel("")
        self.price.setObjectName("assetPrice")
        self.price.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.change = QLabel("")
        self.change.setObjectName("assetChange")
        self.change.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        quotes.addWidget(self.price)
        quotes.addWidget(self.change)
        head.addWidget(self.icon)
        head.addLayout(titles, 1)
        head.addLayout(quotes)

        chart_host = QWidget()
        chart_layout = QVBoxLayout(chart_host)
        chart_layout.setContentsMargins(EDGE, 0, EDGE, 0)

        chart_layout.setSpacing(3)
        self.shimmer = ShimmerBox()
        self.chart = PriceChart()
        self.chart.scrubbed.connect(self._on_chart_scrub)
        self._market_price = None
        self._market_change = None
        self._scrubbing = False
        self.chart_error = QLabel("")
        self.chart_error.setObjectName("hint")
        self.chart_error.setAlignment(Qt.AlignCenter)
        self.chart_date = QLabel("")
        self.chart_date.setObjectName("chartDate")
        self.chart_date.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.chart_date.setFixedHeight(18)
        chart_layout.addWidget(self.shimmer)
        chart_layout.addWidget(self.chart)
        chart_layout.addWidget(self.chart_date)
        chart_layout.addWidget(self.chart_error)

        periods = QHBoxLayout()
        periods.setContentsMargins(EDGE, 0, EDGE, 0)
        periods.addStretch(1)
        self._period_buttons: dict[int, QPushButton] = {}
        for text, days in _PERIODS:
            button = QPushButton(text)
            button.setObjectName("periodChip")
            button.setCursor(Qt.PointingHandCursor)
            button.setCheckable(True)
            button.clicked.connect(lambda _checked=False, value=days: self._set_days(value))
            periods.addWidget(button)
            self._period_buttons[days] = button
        periods.addStretch(1)

        self.balance_caption = QLabel("Your balance")
        self.balance_caption.setObjectName("assetSection")
        self.balance_caption.setContentsMargins(EDGE, 8, EDGE, 0)

        self.balance_row = QWidget()
        self.balance_row.setObjectName("coinRow")
        self.balance_row.setAttribute(Qt.WA_StyledBackground, True)
        balance_layout = QHBoxLayout(self.balance_row)
        balance_layout.setContentsMargins(10, 8, 10, 8)
        balance_layout.setSpacing(12)
        self.row_icon = QLabel()
        self.row_icon.setFixedSize(30, 30)
        names_host = QWidget()
        names_host.setObjectName("coinNames")
        names_host.setAttribute(Qt.WA_StyledBackground, True)
        names_host.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        names = QVBoxLayout(names_host)
        names.setContentsMargins(0, 0, 0, 0)
        names.setSpacing(2)
        title_line = QHBoxLayout()
        title_line.setContentsMargins(0, 0, 0, 0)
        title_line.setSpacing(10)
        self.row_name = QLabel("")
        self.row_name.setObjectName("coinName")
        self.row_name.setTextFormat(Qt.PlainText)
        self.full_address = CopyLabel(self.copy_text, "coinName")
        self.full_address.setWordWrap(True)
        self.full_address.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        self.full_address.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        title_line.addWidget(self.row_name)
        title_line.addWidget(self.full_address, 1)
        self.row_sub = QLabel("")
        self.row_sub.setObjectName("coinSubtitle")
        self.row_sub.setTextFormat(Qt.PlainText)
        names.addLayout(title_line)
        names.addWidget(self.row_sub)
        amounts = QVBoxLayout()
        amounts.setContentsMargins(0, 0, 0, 0)
        self.usd = CopyValue("", self.copy_balance, "coinUsd")
        self.usd.setAlignment(Qt.AlignRight)
        self.native = CopyValue("", self.copy_balance, "coinNative")
        self.native.setAlignment(Qt.AlignRight)
        amounts.addWidget(self.usd)
        amounts.addWidget(self.native)
        balance_layout.addWidget(self.row_icon)
        balance_layout.addWidget(names_host, 1)
        balance_layout.addLayout(amounts)
        balance_wrap = QHBoxLayout()
        balance_wrap.setContentsMargins(EDGE, 0, EDGE, 0)
        balance_wrap.addWidget(self.balance_row)

        self.branches = BranchPanel(self.copy_text, self.copy_balance)
        branch_wrap = QHBoxLayout()
        branch_wrap.setContentsMargins(EDGE, 0, EDGE, 0)
        branch_wrap.addWidget(self.branches)

        actions = QHBoxLayout()
        actions.setContentsMargins(EDGE, 4, EDGE, 4)
        actions.setSpacing(12)
        actions.addStretch(1)
        self.send_button = QPushButton("Send")
        self.send_button.setObjectName("listPrimary")
        self.send_button.setCursor(Qt.PointingHandCursor)
        self.send_button.clicked.connect(self.send)
        self.receive_button = QPushButton("Receive")
        self.receive_button.setObjectName("listGhost")
        self.receive_button.setCursor(Qt.PointingHandCursor)
        self.receive_button.clicked.connect(self.receive)
        actions.addWidget(self.send_button)
        actions.addWidget(self.receive_button)
        actions.addStretch(1)

        rule_row = QHBoxLayout()
        rule_row.setContentsMargins(EDGE, 4, EDGE, 4)
        self.rule = QFrame()
        self.rule.setObjectName("accountRule")
        self.rule.setFrameShape(QFrame.HLine)
        self.rule.setFixedHeight(1)
        rule_row.addWidget(self.rule)

        explorer_wrap = QHBoxLayout()
        explorer_wrap.setContentsMargins(EDGE, 8, EDGE, 4)
        self.explorer_box = QFrame()
        self.explorer_box.setObjectName("explorerBox")
        self.explorer_box.setAttribute(Qt.WA_StyledBackground, True)
        explorer_line = QHBoxLayout(self.explorer_box)
        explorer_line.setContentsMargins(16, 12, 16, 12)
        explorer_line.setSpacing(6)
        explorer_line.addStretch(1)
        explorer_ask = QLabel("Can't find your transaction?")
        explorer_ask.setObjectName("explorerAsk")
        self.explorer_link = QLabel("Check explorer")
        self.explorer_link.setObjectName("explorerLink")
        self.explorer_link.setCursor(Qt.PointingHandCursor)
        self.explorer_link.mousePressEvent = self._open_explorer
        explorer_line.addWidget(explorer_ask)
        explorer_line.addWidget(self.explorer_link)
        explorer_line.addStretch(1)
        explorer_wrap.addWidget(self.explorer_box)

        self.history_host = QWidget()
        self.history_layout = QVBoxLayout(self.history_host)
        self.history_layout.setContentsMargins(EDGE, 0, EDGE, 0)
        self.history_layout.setSpacing(2)

        self.notice = QLabel("")
        self.notice.setObjectName("hint")
        self.notice.setContentsMargins(EDGE, 0, EDGE, 0)

        root.addLayout(head)
        chart_block = QVBoxLayout()
        chart_block.setContentsMargins(0, 0, 0, 0)

        chart_block.setSpacing(5)
        chart_block.addWidget(chart_host)
        chart_block.addLayout(periods)
        root.addLayout(chart_block)
        root.addWidget(self.balance_caption)
        root.addLayout(balance_wrap)
        root.addLayout(branch_wrap)
        root.addLayout(actions)
        root.addLayout(rule_row)
        root.addLayout(explorer_wrap)
        root.addWidget(self.notice)
        root.addWidget(self.history_host)
        root.addStretch(1)
        self._mark_period()

    def open_row(self, row: Holding, shown: str | None, wallet_id: str, account_number: int) -> None:
        self.row = row
        self._fallback = shown
        self.wallet_id = wallet_id
        self.account_number = account_number
        self._shown = None
        self._scrubbing = False
        self.notice.clear()
        self.title.setText(asset_name(row))
        self.subtitle.setText(asset_subtitle(row))
        pixmap = coin_icon(row, _ICON)
        self.icon.setPixmap(pixmap)
        self.row_icon.setPixmap(coin_icon(row, 30))
        self.row_name.setText(asset_name(row))
        self.row_sub.setText(asset_subtitle(row))
        if not self._watching:
            self.window.core.ctx.portfolio.watch(self._listener)
            self._watching = True
        log_screen("AssetPage", f"opened {row.symbol}")
        self.window.core.open_asset(row, self._days)
        self._show_amounts()

    def _on_portfolio(self) -> None:
        if self.isVisible() and self.row is not None:
            self._show_amounts()

    def _view(self):
        return self.window.core.asset_view(
            self.wallet_id, self.account_number, self.row, self._fallback, self._days,
        )

    def _set_days(self, days: int) -> None:
        if self.row is None:
            return
        self._days = days
        self._mark_period()
        self._shown = None
        self._scrubbing = False
        self.window.core.open_asset(self.row, days)
        self._show_amounts()

    def _mark_period(self) -> None:
        for days, button in self._period_buttons.items():
            button.setChecked(days == self._days)
            button.setProperty("on", "true" if days == self._days else "false")
            button.style().unpolish(button)
            button.style().polish(button)

    def _show_amounts(self) -> None:
        try:
            view = self._view()
        except Exception as err:
            log_screen_error("AssetPage", f"amounts failed to load: {type(err).__name__}")
            return
        chart = view.chart
        signature = (
            view.usd, view.native, view.address, tuple(
                (item.get("role"), item.get("address"), item.get("amount"))
                for item in view.branch_items
            ),
            None if chart is None else (chart.loading, chart.error, tuple(chart.points), chart.days),
            tuple((item.get("title"), item.get("subtitle"), item.get("amount"), item.get("ok"))
                  for item in view.history_items),
            self._days, view.market_price, view.market_change,
        )
        if signature == self._shown:
            return
        self._shown = signature
        self._market_price = view.market_price
        self._market_change = view.market_change
        if not self._scrubbing:
            self.price.setText(view.market_price or "...")
            self._paint_change(view.market_change)
        self._paint_chart(chart)
        self.full_address.set_address(view.address)
        self.usd.set_value(view.usd)
        self.native.set_value(view.native)
        self.branches.set_items(view.branch_items)
        self._fill_history(view.history_items)

    def _on_chart_scrub(self, point) -> None:
        if point is None:
            self._scrubbing = False
            self.chart_date.clear()
            self.price.setText(self._market_price or "...")
            self._paint_change(self._market_change)
            return
        stamp, price = point
        self._scrubbing = True
        self.chart_date.setText(self.chart.hover_date())
        self.price.setText(f"{price:,.2f} $".replace(",", " "))
        first = self.chart.first_price()
        if first:
            delta = (price - first) / first * 100
            sign = "+" if delta >= 0 else ""
            self._paint_change(f"{sign}{delta:.2f}%")
        else:
            self._paint_change(None)

    def _paint_change(self, text: str | None) -> None:
        value = text or ""
        self.change.setText(value)
        if value.startswith("+"):
            name = "assetChangeUp"
        elif value.startswith("-"):
            name = "assetChangeDown"
        else:
            name = "assetChange"
        self.change.setObjectName(name)
        self.change.style().unpolish(self.change)
        self.change.style().polish(self.change)

    def _paint_chart(self, chart) -> None:
        ready = chart is not None and len(chart.points) >= 2
        loading = chart is None or chart.loading or (not ready and not (chart and chart.error))
        self.shimmer.setVisible(loading and not ready)
        self.chart.setVisible(ready)
        if ready:
            self.chart.set_points(chart.points)
            self.chart_error.hide()
            return
        if chart is not None and chart.error and not chart.loading:
            self.chart_error.setText("Chart is unavailable right now")
            self.chart_error.show()
            self.shimmer.hide()
            return
        self.chart_error.hide()

    def _fill_history(self, items: list[dict]) -> None:
        while self.history_layout.count():
            taken = self.history_layout.takeAt(0)
            widget = taken.widget()
            if widget is not None:
                widget.deleteLater()
        if not items:
            empty = QLabel("No transactions yet")
            empty.setObjectName("hint")
            self.history_layout.addWidget(empty)
            self.history_layout.addStretch(1)
            return
        last_day = None
        for item in items:
            day = item.get("day")
            if day != last_day:
                label = QLabel(day or "")
                label.setObjectName("txDay")
                self.history_layout.addWidget(label)
                last_day = day
            self.history_layout.addWidget(TxCard(item, self.copy_text, self.copy_balance))
        self.history_layout.addStretch(1)

    def _open_explorer(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.open_explorer()
            event.accept()

    def open_explorer(self) -> None:
        if self.row is None:
            return
        url = self.window.core.explorer_url(self.row)
        if not url:
            self.notice.setText("No explorer is known for this network")
            return
        QDesktopServices.openUrl(QUrl(url))
        log_screen("AssetPage", f"explorer {self.row.symbol}")

    def copy_text(self, address: str) -> None:
        if not address:
            return
        if self.window.core.ctx.copy_text(address):
            if self.row is not None:
                log_screen("AssetPage", f"address copied {self.row.symbol}")
            self.window.show_alert("Address copied")
            return
        self.notice.setText("Clipboard did not accept the text")

    def copy_balance(self, text: str) -> None:
        if not copyable_amount(text):
            return
        if self.window.core.ctx.copy_text(text):
            if self.row is not None:
                log_screen("AssetPage", f"balance copied {self.row.symbol}")
            self.window.show_alert("Balance copied")
            return
        self.notice.setText("Clipboard did not accept the text")

    def copy_address(self) -> None:
        if self.row is None:
            return
        self.copy_text(self.window.core.public_address(self.row))

    def receive(self) -> None:
        if self.row is None:
            return
        address = self.window.core.public_address(self.row)
        if self._receive is None:
            self._receive = ReceivePopup(self.window)
        self._receive.show_coin(self.row.symbol, address, self.copy_address)
        self._receive.adjustSize()
        x = self.window.mapToGlobal(QPoint((self.window.width() - self._receive.width()) // 2, 0)).x()
        y = self.window.mapToGlobal(QPoint(0, 120)).y()
        pos = QPoint(x, y)
        self._receive.prepare_glass(self.window, pos)
        self._receive.move(pos)
        self._receive.show()
        log_screen("AssetPage", f"Receive {self.row.symbol}")

    def send(self) -> None:
        if self.row is None:
            return
        log_screen("AssetPage", f"→ SendPage {self.row.symbol}")
        self.window.show_send(self.row, self.wallet_id, self.account_number)
