"""Monero accounts screen."""

from __future__ import annotations

import asyncio
from decimal import Decimal, InvalidOperation

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QProgressBar,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from walletcore import MoneroAccountRow, WalletFileError, WalletServiceError
from walletcore.runtime.journal import log_screen, log_screen_error

from ui.catalog import chain_logo, chain_name
from ui.fonts import MONO_FAMILY, UI_FAMILY
from ui.style import EDGE
from ui.widgets.chart import PriceChart, ShimmerBox
from ui.widgets.coin import TokenAddress, TokenList
from ui.widgets.copy import PENDING, AmountCell, copyable_amount
from ui.widgets.glass import GlassPopup
from ui.widgets.wallet_row import GearButton

_ICON = 30
_PERIODS = (("1D", 1), ("1W", 7), ("1M", 30), ("1Y", 365))


class _CurrentStack(QStackedWidget):
    """Stack height is the height of the open page, not the tallest one."""

    def sizeHint(self):
        page = self.currentWidget()
        if page is None:
            return super().sizeHint()
        return page.sizeHint()

    def minimumSizeHint(self):
        page = self.currentWidget()
        if page is None:
            return super().minimumSizeHint()
        return page.minimumSizeHint()


def _logo(size: int) -> QPixmap:
    path = chain_logo("monero")
    source = QPixmap(str(path)) if path is not None else QPixmap()
    canvas = QPixmap(size, size)
    canvas.fill(Qt.transparent)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing)
    clip = QPainterPath()
    clip.addEllipse(0, 0, size, size)
    painter.setClipPath(clip)
    if source.isNull():
        painter.fillPath(clip, QColor("#3a3a3c"))
        painter.setPen(QColor("#e0e2ea"))
        mark = QFont(UI_FAMILY)
        mark.setPixelSize(8)
        mark.setWeight(QFont.Bold)
        painter.setFont(mark)
        painter.drawText(canvas.rect(), Qt.AlignCenter, "XMR")
    else:
        painter.drawPixmap(0, 0, size, size, source)
    painter.end()
    return canvas


class MoneroRow(QWidget):
    def __init__(self, row: MoneroAccountRow, on_copy_address, on_copy_balance, on_open) -> None:
        super().__init__()
        self.row = row
        self._on_open = on_open
        self.setObjectName("tokenRow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(72)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        self.title = QLabel(row.title)
        self.title.setObjectName("tokenName")
        self.title.setFixedWidth(180)
        self.title.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        self.address = TokenAddress(row.address, on_copy_address, lambda: on_open(row))
        self.setCursor(Qt.PointingHandCursor)

        amounts_host = QWidget()
        amounts_host.setObjectName("coinNames")
        amounts_host.setAttribute(Qt.WA_StyledBackground, True)
        amounts = QVBoxLayout(amounts_host)
        amounts.setContentsMargins(0, 0, 0, 0)
        amounts.setSpacing(2)
        self.usd = AmountCell("tokenUsd", on_copy_balance, 78, 16)
        self.native = AmountCell("tokenNative", on_copy_balance, 88, 14)
        amounts.addWidget(self.usd)
        amounts.addWidget(self.native)
        self._amounts_host = amounts_host
        self.balance_value = row.balance

        layout.addWidget(self.title, 0, Qt.AlignVCenter)
        layout.addWidget(self.address, 0, Qt.AlignVCenter)
        layout.addStretch(1)
        layout.addWidget(amounts_host, 0, Qt.AlignVCenter)
        self.set_amounts("...", f"{row.balance} XMR" if row.balance not in PENDING else "...")

    def set_amounts(self, usd: str, native: str) -> None:
        self.usd.set_value(usd)
        self.native.set_value(native)
        usd_font = QFont(UI_FAMILY)
        usd_font.setPixelSize(16)
        usd_font.setWeight(QFont.DemiBold)
        native_font = QFont(MONO_FAMILY)
        native_font.setPixelSize(14)
        width = max(
            QFontMetrics(usd_font).horizontalAdvance(self.usd.label.text()),
            QFontMetrics(native_font).horizontalAdvance(self.native.label.text()),
            72,
        )
        self._amounts_host.setMinimumWidth(width)

    def set_edge(self, *, first: bool, last: bool) -> None:
        """First and last rows keep the card rounding on hover."""
        self.setProperty("first", "true" if first else "false")
        self.setProperty("last", "true" if last else "false")
        self.style().unpolish(self)
        self.style().polish(self)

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
            self._on_open(self.row)
            event.accept()
            return
        super().mousePressEvent(event)


class MoneroPage(QWidget):
    def __init__(self, window) -> None:
        super().__init__()
        self.window = window
        self.wallet_id: str | None = None
        self._price_task: asyncio.Task | None = None
        self._days = 7
        self._market_price: str | None = None
        self._market_change: str | None = None
        self._scrubbing = False
        self._chart_shown = None
        self._listener = self._on_portfolio
        self._watching = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 16, 0, 16)
        layout.setSpacing(8)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(page)
        self.scroll.setObjectName("coinScroll")
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        outer.addWidget(self.scroll)

        head = QHBoxLayout()
        head.setContentsMargins(EDGE, 0, EDGE, 0)
        head.setSpacing(12)
        self.icon = QLabel()
        self.icon.setFixedSize(_ICON, _ICON)
        self.icon.setPixmap(_logo(_ICON))
        self.coin_name = QLabel(chain_name("monero"))
        self.coin_name.setObjectName("moneroTitle")
        quotes = QVBoxLayout()
        quotes.setContentsMargins(0, 0, 0, 0)
        quotes.setSpacing(2)
        self.price = QLabel("...")
        self.price.setObjectName("moneroPrice")
        self.price.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.change = QLabel("")
        self.change.setObjectName("moneroChange")
        self.change.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        quotes.addWidget(self.price)
        quotes.addWidget(self.change)
        head.addWidget(self.icon)
        head.addWidget(self.coin_name)
        head.addStretch(1)
        head.addLayout(quotes)

        name_row = QHBoxLayout()
        name_row.setContentsMargins(EDGE, 0, EDGE, 0)
        name_row.setSpacing(8)
        self.wallet_name = QLabel("")
        self.wallet_name.setObjectName("accountWalletName")
        self.wallet_name.setTextFormat(Qt.PlainText)
        self.settings_button = GearButton("moneroGear", hover="#ff6600")
        self.settings_button.clicked.connect(self._open_settings)
        name_row.addWidget(self.wallet_name, 0, Qt.AlignVCenter)
        name_row.addWidget(self.settings_button, 0, Qt.AlignVCenter)
        name_row.addStretch(1)

        rule_row = QHBoxLayout()
        rule_row.setContentsMargins(EDGE, 0, EDGE, 0)
        self.rule = QFrame()
        self.rule.setObjectName("accountRule")
        self.rule.setFrameShape(QFrame.HLine)
        self.rule.setFixedHeight(1)
        rule_row.addWidget(self.rule)

        self.error = QLabel("")
        self.error.setObjectName("error")
        self.error.setContentsMargins(EDGE, 0, EDGE, 0)

        accounts_row = QHBoxLayout()
        accounts_row.setContentsMargins(EDGE, 0, EDGE, 0)
        self.accounts_caption = QLabel("ACCOUNTS")
        self.accounts_caption.setObjectName("tokensCaption")
        caption_font = QFont(UI_FAMILY)
        caption_font.setPixelSize(12)
        caption_font.setWeight(QFont.DemiBold)
        caption_font.setLetterSpacing(QFont.AbsoluteSpacing, 0.4)
        self.accounts_caption.setFont(caption_font)
        accounts_row.addWidget(self.accounts_caption, 0, Qt.AlignVCenter)
        accounts_row.addStretch(1)

        self.list_host = QWidget()
        host_layout = QVBoxLayout(self.list_host)
        host_layout.setContentsMargins(EDGE, 0, EDGE, 0)
        host_layout.setSpacing(0)
        self.account_list = TokenList()
        self.list_layout = self.account_list.layout()
        host_layout.addWidget(self.account_list)
        host_layout.addStretch(1)

        chart_host = QWidget()
        chart_layout = QVBoxLayout(chart_host)
        chart_layout.setContentsMargins(EDGE, 0, EDGE, 0)

        chart_layout.setSpacing(3)
        self.shimmer = ShimmerBox()
        self.chart = PriceChart()
        self.chart.scrubbed.connect(self._on_chart_scrub)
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

        period_rule_row = QHBoxLayout()
        period_rule_row.setContentsMargins(EDGE, 0, EDGE, 0)
        self.period_rule = QFrame()
        self.period_rule.setObjectName("accountRule")
        self.period_rule.setFrameShape(QFrame.HLine)
        self.period_rule.setFixedHeight(1)
        period_rule_row.addWidget(self.period_rule)

        create_row = QHBoxLayout()
        create_row.setContentsMargins(EDGE, 0, EDGE, 0)
        create_row.addStretch(1)
        self.create_button = QPushButton("Create new account")
        self.create_button.setObjectName("moneroCreate")
        self.create_button.setCursor(Qt.PointingHandCursor)
        self.create_button.clicked.connect(self.create_account)
        self.connect_button = QPushButton("Connect")
        self.connect_button.setObjectName("moneroCreate")
        self.connect_button.setCursor(Qt.PointingHandCursor)
        self.connect_button.clicked.connect(self.connect_wallet)
        self.stop_button = QPushButton("Stop")
        self.stop_button.setObjectName("moneroCreate")
        self.stop_button.setCursor(Qt.PointingHandCursor)
        self.stop_button.clicked.connect(self.stop_wallet)
        self.stop_button.hide()
        create_row.addWidget(self.connect_button)
        create_row.addWidget(self.stop_button)
        create_row.addWidget(self.create_button)

        self.progress = QProgressBar()
        self.progress.setObjectName("moneroProgress")
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8)
        self.progress_text = QLabel("")
        self.progress_text.setObjectName("moneroPrice")
        self.block_text = QLabel("")
        self.block_text.setObjectName("moneroBlock")
        self.block_text.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.setSpacing(12)
        status_row.addWidget(self.progress_text, 1)
        status_row.addWidget(self.block_text)
        self.progress_host = QWidget()
        progress_layout = QVBoxLayout(self.progress_host)
        progress_layout.setContentsMargins(EDGE, 0, EDGE, 0)
        progress_layout.setSpacing(4)
        progress_layout.addWidget(self.progress)
        progress_layout.addLayout(status_row)
        self.progress_host.hide()

        self._sync_timer = QTimer(self)
        self._sync_timer.timeout.connect(self._refresh_sync)
        self._sync_mark = None
        self._confirm: _SyncConfirm | None = None
        self._settings: _MoneroSettings | None = None

        layout.addLayout(head)
        layout.addLayout(name_row)
        layout.addLayout(rule_row)
        chart_block = QVBoxLayout()
        chart_block.setContentsMargins(0, 0, 0, 0)

        chart_block.setSpacing(4)
        chart_block.addWidget(chart_host)
        chart_block.addLayout(periods)
        layout.addLayout(chart_block)
        layout.addLayout(period_rule_row)
        layout.addLayout(create_row)
        layout.addWidget(self.progress_host)
        layout.addWidget(self.error)
        layout.addLayout(accounts_row)
        layout.addWidget(self.list_host)
        layout.addStretch(1)
        self._mark_period()
        self._paint_chart(None)

    def open_wallet(self, wallet_id: str) -> None:
        self.wallet_id = wallet_id
        self._scrubbing = False
        self._chart_shown = None
        if not self._watching:
            self.window.core.ctx.portfolio.watch(self._listener)
            self._watching = True
        log_screen("MoneroPage", f"opened, wallet={wallet_id}")
        self.reload()
        self._refresh_sync()
        self._sync_timer.start(3000)
        self.window.core.request_monero_chart(self._days)
        self._show_chart()
        self._ask_price()

    def reload(self) -> None:
        try:
            log_screen("MoneroPage", "→ core.open_monero()")
            view = self.window.core.open_monero(self.wallet_id)
        except (WalletFileError, WalletServiceError) as err:
            self.error.setText(str(err))
            return
        self.error.clear()
        self.wallet_name.setText(view.name)
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        last = len(view.accounts) - 1
        for index, row in enumerate(view.accounts):
            widget = MoneroRow(row, self._copy_address, self._copy_balance, self._open_account)
            widget.set_edge(first=index == 0, last=index == last)
            widget.set_amounts(self._usd_text(row.balance), self._native_text(row.balance))
            self.list_layout.addWidget(widget)

    def connect_wallet(self) -> None:
        if self.wallet_id is None:
            return
        log_screen("MoneroPage", "→ core.connect_monero()")
        try:
            result = self.window.core.connect_monero(self.wallet_id)
        except (WalletFileError, WalletServiceError) as err:
            self.error.setText(str(err))
            return
        except Exception as err:
            log_screen_error("MoneroPage", f"scan did not start: {type(err).__name__}")
            self.error.setText("Could not start Monero")
            return
        if result == "busy":
            self._ask_replace()
            return
        self._refresh_sync()

    def stop_wallet(self) -> None:
        log_screen("MoneroPage", "→ core.stop_monero()")
        asyncio.create_task(self._stop_wallet())

    async def _stop_wallet(self) -> None:
        try:
            await self.window.core.stop_monero()
        except Exception as err:
            log_screen_error("MoneroPage", f"scan did not stop: {type(err).__name__}")
            self.error.setText("Could not stop Monero")
            return
        self._refresh_sync()
        self.reload()

    def _ask_replace(self) -> None:
        if self._confirm is not None:
            self._confirm.close()
        self._confirm = _SyncConfirm(self.window)
        self._confirm.ask(self._replace_sync)

    def _replace_sync(self) -> None:
        if self.wallet_id is None:
            return
        try:
            self.window.core.connect_monero(self.wallet_id, replace=True)
        except (WalletFileError, WalletServiceError) as err:
            self.error.setText(str(err))
            return
        except Exception as err:
            log_screen_error("MoneroPage", f"scan did not switch: {type(err).__name__}")
            self.error.setText("Could not start Monero")
            return
        self._refresh_sync()

    def _refresh_sync(self) -> None:
        if self.wallet_id is None:
            return
        status = self.window.core.monero_status()
        mine = status.running and status.wallet_id == self.wallet_id
        self.connect_button.setVisible(not mine)
        self.stop_button.setVisible(mine)
        self.progress_host.setVisible(mine or (status.wallet_id == self.wallet_id and bool(status.error)))
        if self._settings is not None and self._settings.isVisible():
            self._settings.set_locked(mine)
        if status.wallet_id != self.wallet_id:
            return
        if status.error and not status.running:
            self.progress_text.setText(f"Sync stopped: {status.error}")
            self.progress.setValue(0)
            return
        if not status.running:
            return
        self.progress.setRange(0, status.span)
        self.progress.setValue(min(status.done, status.span))
        if status.caught_up:
            self.progress_text.setText("Wallet is synchronized")
        elif status.tip <= 0:
            self.progress_text.setText("Scanning…")
        else:
            self.progress_text.setText(f"{status.remaining} blocks left")
        if status.scanned > 0:
            self.block_text.setText(f"block {status.scanned}")
        else:
            self.block_text.clear()
        mark = (status.scanned, status.caught_up, status.error)
        if mark != self._sync_mark:
            self._sync_mark = mark
            self._refresh_balances()

    def _refresh_balances(self) -> None:
        try:
            view = self.window.core.open_monero(self.wallet_id)
        except (WalletFileError, WalletServiceError):
            return
        rows = [row for row in self.findChildren(MoneroRow) if row.parent() is not None]
        by_index = {row.row.index: row for row in rows}
        for item in view.accounts:
            row = by_index.get(item.index)
            if row is not None:
                row.balance_value = item.balance
                row.set_amounts(self._usd_text(item.balance), self._native_text(item.balance))

    def _refresh_amounts(self) -> None:
        for row in self.findChildren(MoneroRow):
            if row.parent() is None:
                continue
            row.set_amounts(self._usd_text(row.balance_value), self._native_text(row.balance_value))

    def _native_text(self, balance: str) -> str:
        if not balance or balance in PENDING:
            return "..."
        return f"{balance} XMR"

    def _usd_text(self, balance: str) -> str:
        if not balance or balance in PENDING:
            return "..."
        price = self._price_number()
        if price is None:
            return "..."
        try:
            total = Decimal(balance) * Decimal(str(price))
        except (InvalidOperation, ValueError):
            return "..."
        return f"{total.quantize(Decimal('0.01'))} $"

    def _price_number(self) -> Decimal | None:
        text = self._market_price or ""
        if not text or text in PENDING or text == "n/a":
            return None
        cleaned = text.replace("$", "").replace(" ", "").replace(",", "")
        try:
            return Decimal(cleaned)
        except InvalidOperation:
            return None

    def create_account(self) -> None:
        if self.wallet_id is None:
            return
        try:
            log_screen("MoneroPage", "→ core.add_monero_account()")
            self.window.core.add_monero_account(self.wallet_id)
        except (WalletFileError, WalletServiceError) as err:
            self.error.setText(str(err))
            return
        self.reload()

    def _ask_price(self) -> None:
        if self._price_task is not None and not self._price_task.done():
            return
        if not self._market_price:
            self.price.setText("...")
        self._price_task = asyncio.create_task(self._load_price())

    async def _load_price(self) -> None:
        wallet_id = self.wallet_id
        try:
            text = await self.window.core.xmr_usd()
        except asyncio.CancelledError:
            return
        if self.wallet_id != wallet_id or self._scrubbing:
            return
        if self._market_price:
            return
        self._market_price = text
        self.price.setText(text)
        self._refresh_amounts()

    def _on_portfolio(self) -> None:
        if self.wallet_id is not None:
            self._show_chart()

    def _set_days(self, days: int) -> None:
        self._days = days
        self._mark_period()
        self._chart_shown = None
        self._scrubbing = False
        self.window.core.request_monero_chart(days)
        self._show_chart()

    def _mark_period(self) -> None:
        for days, button in self._period_buttons.items():
            button.setChecked(days == self._days)
            button.setProperty("on", "true" if days == self._days else "false")
            button.style().unpolish(button)
            button.style().polish(button)

    def _show_chart(self) -> None:
        chart, price, change = self.window.core.monero_chart(self._days)
        signature = None if chart is None else (
            chart.loading, chart.error, tuple(chart.points), chart.days,
        )
        if signature == self._chart_shown and price == self._market_price:
            return
        self._chart_shown = signature
        self._market_price = price
        self._market_change = change
        if not self._scrubbing:
            if price:
                self.price.setText(price)
            self._paint_change(change)
        self._paint_chart(chart)
        self._refresh_amounts()

    def _on_chart_scrub(self, point) -> None:
        if point is None:
            self._scrubbing = False
            self.chart_date.clear()
            self.price.setText(self._market_price or self.price.text() or "...")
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
            name = "moneroChangeUp"
        elif value.startswith("-"):
            name = "moneroChangeDown"
        else:
            name = "moneroChange"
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

    def _open_settings(self) -> None:
        if self.wallet_id is None:
            return
        try:
            created, restore = self.window.core.monero_settings(self.wallet_id)
        except (WalletFileError, WalletServiceError) as err:
            self.error.setText(str(err))
            return
        if self._settings is not None:
            self._settings.close()
        self._settings = _MoneroSettings(
            self.window, self._save_settings, self._load_mnemonics, self.settings_button,
        )
        self._settings.open_for(created, restore, locked=self._settings_locked())

    def _settings_locked(self) -> bool:
        status = self.window.core.monero_status()
        return bool(self.wallet_id and status.running and status.wallet_id == self.wallet_id)

    def _load_mnemonics(self) -> tuple[str, str]:
        if self.wallet_id is None:
            raise WalletServiceError("no wallet")
        log_screen("MoneroPage", "→ core.monero_mnemonics()")
        return self.window.core.monero_mnemonics(self.wallet_id)

    def _save_settings(self, created: str, restore: str) -> str | None:
        if self.wallet_id is None:
            return "no wallet"
        if self._settings_locked():
            return "stop the scan before changing the date or restore height"
        try:
            log_screen("MoneroPage", "→ core.save_monero_settings()")
            self.window.core.save_monero_settings(self.wallet_id, created, restore)
        except (WalletFileError, WalletServiceError) as err:
            return str(err)
        self.window.show_alert("Saved")
        return None

    def _open_account(self, row: MoneroAccountRow) -> None:
        if self.wallet_id is None:
            return
        log_screen("MoneroPage", f"→ account #{row.index}")
        self.window.show_monero_account(self.wallet_id, row.index)

    def _copy_address(self, address: str) -> None:
        if not address or address in PENDING:
            return
        if self.window.core.ctx.copy_text(address):
            log_screen("MoneroPage", "address copied")
            self.window.show_alert("Address copied")
            return
        self.error.setText("Clipboard did not accept the text")

    def _copy_balance(self, text: str) -> None:
        if not copyable_amount(text):
            return
        if self.window.core.ctx.copy_text(text):
            log_screen("MoneroPage", "balance copied")
            self.window.show_alert("Balance copied")
            return
        self.error.setText("Clipboard did not accept the text")


class _MoneroSettings(GlassPopup):
    def __init__(self, window, on_save, load_mnemonics, gear) -> None:
        super().__init__(window, "receivePopup")
        self.window = window
        self._on_save = on_save
        self._load_mnemonics = load_mnemonics
        self._gear = gear
        self._words12 = ""
        self._words25 = ""
        self._phrase = ""
        layout = QVBoxLayout(self.content)
        layout.setContentsMargins(0, 0, 0, 0)
        self.pages = _CurrentStack()
        self.pages.addWidget(self._menu_page())
        self.pages.addWidget(self._change_page())
        self.pages.addWidget(self._export_page())
        self.pages.addWidget(self._phrase_page())
        layout.addWidget(self.pages)
        self.setFixedWidth(420)

    def _menu_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)
        change = QPushButton("Change data")
        change.setObjectName("listGhost")
        change.setCursor(Qt.PointingHandCursor)
        change.clicked.connect(self._show_change)
        export = QPushButton("Export data")
        export.setObjectName("listGhost")
        export.setCursor(Qt.PointingHandCursor)
        export.clicked.connect(self._show_export)
        layout.addWidget(change)
        layout.addWidget(export)
        return page

    def _change_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)
        created_label = QLabel("created")
        created_label.setObjectName("fieldLabel")
        self.created = QLineEdit()
        self.created.setObjectName("sendField")
        self.created.setPlaceholderText("DD.MM.YYYY")
        height_label = QLabel("restore height")
        height_label.setObjectName("fieldLabel")
        self.restore = QLineEdit()
        self.restore.setObjectName("sendField")
        self.restore.setPlaceholderText("optional, empty uses the date")
        self.error = QLabel("")
        self.error.setObjectName("error")
        self.error.setWordWrap(True)
        buttons = QHBoxLayout()
        back = QPushButton("Back")
        back.setObjectName("listGhost")
        back.clicked.connect(self._show_menu)
        self.save = QPushButton("Save")
        self.save.setObjectName("moneroCreate")
        self.save.clicked.connect(self._save)
        buttons.addWidget(back)
        buttons.addWidget(self.save)
        layout.addWidget(created_label)
        layout.addWidget(self.created)
        layout.addWidget(height_label)
        layout.addWidget(self.restore)
        layout.addWidget(self.error)
        layout.addLayout(buttons)
        return page

    def _export_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)
        self.export_warn = QLabel(
            "Anyone with this phrase can spend the wallet. "
            "12 words open Cake Wallet. 25 words open Monero GUI."
        )
        self.export_warn.setObjectName("receiveWarn")
        self.export_warn.setWordWrap(True)
        twelve = QPushButton("Mnemonic 12 words")
        twelve.setObjectName("listGhost")
        twelve.setCursor(Qt.PointingHandCursor)
        twelve.clicked.connect(lambda: self._show_phrase(12))
        twenty_five = QPushButton("Mnemonic 25 words")
        twenty_five.setObjectName("listGhost")
        twenty_five.setCursor(Qt.PointingHandCursor)
        twenty_five.clicked.connect(lambda: self._show_phrase(25))
        back = QPushButton("Back")
        back.setObjectName("listGhost")
        back.clicked.connect(self._show_menu)
        layout.addWidget(self.export_warn)
        layout.addWidget(twelve)
        layout.addWidget(twenty_five)
        layout.addWidget(back)
        return page

    def _phrase_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)
        self.phrase_warn = QLabel("")
        self.phrase_warn.setObjectName("receiveWarn")
        self.phrase_warn.setWordWrap(True)
        self.words = QLabel("")
        self.words.setObjectName("phrase")
        self.words.setWordWrap(True)
        self.words.setAlignment(Qt.AlignCenter)
        self.words.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self.copy = QPushButton("Copy")
        self.copy.setObjectName("listPrimary")
        self.copy.setCursor(Qt.PointingHandCursor)
        self.copy.clicked.connect(self._copy_phrase)
        back = QPushButton("Back")
        back.setObjectName("listGhost")
        back.clicked.connect(self._show_export)
        layout.addWidget(self.phrase_warn)
        layout.addWidget(self.words)
        layout.addWidget(self.copy)
        layout.addWidget(back)
        return page

    def open_for(self, created: str, restore: str, *, locked: bool = False) -> None:
        self.created.setText(created)
        self.restore.setText(restore)
        self.error.clear()
        self._clear_phrase()
        self.set_locked(locked)
        self._show_menu()
        self.place_centered(self.window)
        self.show()

    def set_locked(self, locked: bool) -> None:
        """Lock date and height while this wallet is scanning."""
        self.created.setReadOnly(locked)
        self.restore.setReadOnly(locked)
        self.save.setEnabled(not locked)

    def hideEvent(self, event) -> None:
        self._clear_phrase()
        self._gear.update()
        super().hideEvent(event)

    def _show_menu(self) -> None:
        self._clear_phrase()
        self.pages.setCurrentIndex(0)
        self._fit()

    def _show_change(self) -> None:
        self.pages.setCurrentIndex(1)
        self._fit()
        if self.save.isEnabled():
            self.created.setFocus()

    def _show_export(self) -> None:
        self._clear_phrase()
        try:
            self._words12, self._words25 = self._load_mnemonics()
        except (WalletFileError, WalletServiceError) as err:
            self.export_warn.setText(str(err))
            self.pages.setCurrentIndex(2)
            self._fit()
            return
        self.export_warn.setText(
            "Anyone with this phrase can spend the wallet. "
            "12 words open Cake Wallet. 25 words open Monero GUI."
        )
        self.pages.setCurrentIndex(2)
        self._fit()

    def _show_phrase(self, words: int) -> None:
        phrase = self._words12 if words == 12 else self._words25
        if not phrase:
            return
        self._phrase = phrase
        self.phrase_warn.setText(
            "12 words for Cake Wallet." if words == 12 else "25 words for Monero GUI."
        )
        self.words.setText(phrase)
        self.pages.setCurrentIndex(3)
        self._fit()

    def _copy_phrase(self) -> None:
        if not self._phrase:
            return
        if self.window.core.ctx.copy_text(self._phrase):
            log_screen("MoneroPage", "phrase copied")
            self.window.show_alert("Phrase copied")
            return
        self.phrase_warn.setText("Clipboard did not accept the text")

    def _clear_phrase(self) -> None:
        self._phrase = ""
        self._words12 = ""
        self._words25 = ""
        self.words.clear()

    def _fit(self) -> None:
        self.pages.adjustSize()
        self.adjustSize()
        self.place_centered(self.window)
        self._apply_round()

    def _save(self) -> None:
        if not self.save.isEnabled():
            return
        message = self._on_save(self.created.text(), self.restore.text())
        if message:
            self.error.setText(message)
            self._fit()
            return
        self.close()


class _SyncConfirm(GlassPopup):
    """Confirm switching the active Monero scan."""

    def __init__(self, window) -> None:
        super().__init__(window, "walletMenu")
        self.window = window
        layout = QVBoxLayout(self.content)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        text = QLabel(
            "Another Monero wallet is syncing. Stop it and start this one?"
        )
        text.setObjectName("moneroAccountTitle")
        text.setWordWrap(True)
        layout.addWidget(text)
        buttons = QHBoxLayout()
        no = QPushButton("No")
        no.setObjectName("listGhost")
        no.clicked.connect(self.close)
        yes = QPushButton("Yes")
        yes.setObjectName("moneroCreate")
        yes.clicked.connect(self._yes)
        buttons.addWidget(no)
        buttons.addWidget(yes)
        layout.addLayout(buttons)
        self._on_yes = None
        self.setFixedWidth(360)

    def ask(self, on_yes) -> None:
        self._on_yes = on_yes
        self.place_centered(self.window)
        self.show()

    def _yes(self) -> None:
        self.close()
        if self._on_yes is not None:
            self._on_yes()
