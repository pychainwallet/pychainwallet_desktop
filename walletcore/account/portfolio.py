"""In-memory portfolio: balances, history, charts, in-flight tasks. One per AppContext."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from datetime import datetime

from ..runtime.journal import log_error, log_service
from .totals import total_from_assets

NETWORK_ERROR = "network error"
#: Chart refresh TTL. Charts have no schedule.
CHART_TTL = 5 * 60


def chart_key(symbol: str) -> str:
    """Ticker uppercased, or token key as-is. TRON case is preserved."""
    return symbol if ":" in symbol else symbol.upper()


@dataclass
class AssetBalance:
    """One coin of one address.

    text: table line. usd/native: file and clipboard strings. amount_base: smallest units, not stored.
    fetched_at: time.monotonic() of a successful answer. synced: local "DD.MM.YYYY HH:MM".
    """

    key: str
    network: str
    symbol: str
    address: str
    decimals: int
    text: str | None = None
    usd: str | None = None
    native: str | None = None
    amount_base: int | None = None
    error: str | None = None
    fetched_at: float | None = None
    synced: str | None = None

    def is_fresh(self, ttl: float) -> bool:
        if self.error or self.text is None or self.fetched_at is None:
            return False
        return time.monotonic() - self.fetched_at < ttl


@dataclass
class ChartView:
    """Price history. Key is ticker and period."""

    symbol: str
    days: int
    points: list[tuple[int, str]] = field(default_factory=list)
    fetched_at: float | None = None
    error: str | None = None
    loading: bool = False

    def is_fresh(self, ttl: float = CHART_TTL) -> bool:
        if self.fetched_at is None:
            return False
        return time.monotonic() - self.fetched_at < ttl


@dataclass
class HistoryView:
    """Transaction list. error is set when the network failed and there was no list."""

    items: list = field(default_factory=list)
    synced: str | None = None
    error: str | None = None


@dataclass
class AccountSnapshot:
    """Opened account. assets are the same objects as portfolio.assets."""

    wallet_name: str
    account_number: int
    assets: dict[str, AssetBalance] = field(default_factory=dict)


class Portfolio:
    """Opened accounts, balances, history, charts, in-flight tasks."""

    def __init__(self) -> None:
        self.accounts: dict[tuple[str, int], AccountSnapshot] = {}
        self.assets: dict[tuple[str, str], AssetBalance] = {}
        self._inflight: dict[tuple[str, str], asyncio.Task] = {}
        # Key is (symbol, …/0/0 address), even after the table shows the next receive address.
        self._btc: dict[tuple[str, str], object] = {}
        self._history: dict[tuple[str, int, str], HistoryView] = {}
        self._charts: dict[tuple[str, int], ChartView] = {}
        self._listeners: list = []
        # clear() bumps epoch so late answers from before the clear are dropped.
        self._epoch = 0

    @property
    def epoch(self) -> int:
        """Generation. Answers from a previous epoch are not written."""
        return self._epoch

    def notify(self) -> None:
        self._emit()

    def clear(self) -> None:
        self._epoch += 1
        for task in self._inflight.values():
            if not task.done():
                task.cancel()
        self._inflight.clear()
        self.accounts.clear()
        self.assets.clear()
        self._btc.clear()
        self._history.clear()
        self._charts.clear()

    def watch(self, listener) -> None:
        self._listeners.append(listener)

    def unwatch(self, listener) -> None:
        self._listeners = [item for item in self._listeners if item is not listener]

    def seed_history(self, wallet_id: str, account_number: int, symbol: str,
                     items: list, synced: str | None) -> None:
        """Seed history from the file if none is stored yet."""
        key = (wallet_id, account_number, symbol)
        if key in self._history:
            return
        self._history[key] = HistoryView(list(items), synced, None)

    def save_history(self, wallet_id: str, account_number: int, symbol: str,
                     items: list, synced: str | None, epoch: int) -> None:
        if epoch != self._epoch:
            return
        key = (wallet_id, account_number, symbol)
        self._history[key] = HistoryView(list(items), synced, None)
        log_service(f"portfolio: history {symbol} account {account_number}, {len(items)}")
        self._emit()

    def mark_history_error(self, wallet_id: str, account_number: int, symbol: str, epoch: int) -> None:
        """Network error keeps an existing list."""
        if epoch != self._epoch:
            return
        key = (wallet_id, account_number, symbol)
        current = self._history.get(key)
        if current is not None and current.items:
            log_error(f"portfolio: history {symbol} did not arrive, keeping the list")
            return
        self._history[key] = HistoryView([], None, NETWORK_ERROR)
        log_error(f"portfolio: history {symbol} {NETWORK_ERROR}")
        self._emit()

    def history_view(self, wallet_id: str, account_number: int, symbol: str) -> HistoryView | None:
        return self._history.get((wallet_id, account_number, symbol))

    def chart_view(self, symbol: str, days: int) -> ChartView | None:
        return self._charts.get((chart_key(symbol), days))

    def chart_needs_fetch(self, symbol: str, days: int) -> bool:
        """True if the chart is missing or stale and not loading."""
        view = self.chart_view(symbol, days)
        if view is None:
            return True
        if view.loading:
            return False
        return not view.is_fresh()

    def mark_chart_loading(self, symbol: str, days: int) -> None:
        key = (chart_key(symbol), days)
        view = self._charts.get(key) or ChartView(key[0], days)
        view.loading = True
        self._charts[key] = view
        self._emit()

    def save_chart(self, symbol: str, days: int, points: list[tuple[int, str]], epoch: int) -> None:
        if epoch != self._epoch:
            return
        key = (chart_key(symbol), days)
        self._charts[key] = ChartView(
            key[0], days, list(points), time.monotonic(), None, False,
        )
        log_service(f"portfolio: chart {symbol} {days}d, points {len(points)}")
        self._emit()

    def save_chart_error(self, symbol: str, days: int, epoch: int) -> None:
        if epoch != self._epoch:
            return
        key = (chart_key(symbol), days)
        current = self._charts.get(key)
        points = list(current.points) if current is not None else []
        self._charts[key] = ChartView(
            key[0], days, points, time.monotonic(), NETWORK_ERROR, False,
        )
        log_error(f"portfolio: chart {symbol} {NETWORK_ERROR}")
        self._emit()

    def account_total(self, wallet_id: str, account_number: int) -> str | None:
        """Snapshot total. None if the account was not opened this run."""
        account = self.accounts.get((wallet_id, account_number))
        if account is None:
            return None
        return total_from_assets(account.assets.values())

    def _emit(self) -> None:
        for listener in list(self._listeners):
            listener()

    def sync_account(self, name: str, wallet_id: str, account_number: int, rows) -> AccountSnapshot:
        """Bind rows to the snapshot. Key is wallet id and account number. Phrase is not stored."""
        key = (wallet_id, account_number)
        account = self.accounts.get(key)
        if account is None:
            account = AccountSnapshot(name, account_number)
            self.accounts[key] = account
        account.wallet_name = name
        for row in rows:
            account.assets[row.key] = self.touch(row)
        log_service(
            f"portfolio.sync_account() {name} account {account_number}, rows {len(rows)}"
        )
        return account

    def row_id(self, row) -> tuple[str, str]:
        """Snapshot key. Added tokens use the contract key."""
        if getattr(row, "contract", None):
            return (row.key, row.address)
        return (row.symbol, row.address)

    def touch(self, row) -> AssetBalance:
        ident = self.row_id(row)
        asset = self.assets.get(ident)
        if asset is None:
            asset = AssetBalance(row.key, row.network, row.symbol, row.address, row.decimals)
            self.assets[ident] = asset
        return asset

    def find(self, symbol: str, address: str) -> AssetBalance | None:
        return self.assets.get((symbol, address))

    def remember_btc(self, symbol: str, address: str, scan, epoch: int) -> None:
        """Store Bitcoin branches. Foreign epoch is ignored."""
        if epoch != self._epoch:
            return
        self._btc[(symbol, address)] = scan
        log_service(
            f"portfolio: BTC branches {address}, receive {getattr(scan, 'receive_address', '')}"
        )
        self._emit()

    def btc_scan(self, symbol: str, address: str):
        return self._btc.get((symbol, address))

    def cell_text(self, symbol: str, address: str, ttl: float) -> str | None:
        """Cell text: known amount, else error. ttl is unused; freshness is is_fresh."""
        del ttl
        asset = self.find(symbol, address)
        if asset is None:
            return None
        if asset.text:
            return asset.text
        if asset.error:
            return asset.error
        return None

    def flying(self, symbol: str, address: str) -> asyncio.Task | None:
        task = self._inflight.get((symbol, address))
        if task is None or task.done():
            return None
        return task

    def start(self, symbol: str, address: str, factory) -> asyncio.Task:
        """One task per address. factory(epoch) is the load coroutine. Not tied to a screen worker."""
        ident = (symbol, address)
        existing = self.flying(symbol, address)
        if existing is not None:
            log_service(f"portfolio: {symbol} {address} already in flight, no new request")
            return existing
        epoch = self._epoch

        async def runner() -> None:
            try:
                await factory(epoch)
            except asyncio.CancelledError:
                log_service(f"portfolio: task {symbol} cancelled")
                raise
            finally:
                if self._inflight.get(ident) is asyncio.current_task():
                    self._inflight.pop(ident, None)

        task = asyncio.create_task(runner(), name=f"balance-{symbol}")
        self._inflight[ident] = task
        return task

    def save_ok(self, row, usd: str, native: str, amount: int, epoch: int) -> None:
        if epoch != self._epoch:
            return
        asset = self.touch(row)
        asset.usd = usd
        asset.native = native
        asset.text = f"{usd} $ {native} {row.symbol}"
        asset.amount_base = amount
        asset.error = None
        asset.fetched_at = time.monotonic()
        asset.synced = sync_stamp()
        log_service(f"portfolio: {row.symbol} {row.address} saved")
        self._emit()

    def save_error(self, row, epoch: int) -> None:
        if epoch != self._epoch:
            return
        asset = self.touch(row)
        asset.error = NETWORK_ERROR
        asset.fetched_at = None
        if asset.text:
            # Keep the previous amount. error clears freshness.
            log_error(
                f"portfolio: {row.symbol} {row.address} network did not answer, keeping cache"
            )
            self._emit()
            return
        asset.usd = None
        asset.native = None
        log_error(f"portfolio: {row.symbol} {row.address} {NETWORK_ERROR}")
        self._emit()


def sync_stamp() -> str:
    """Local "DD.MM.YYYY HH:MM"."""
    return datetime.now().strftime("%d.%m.%Y %H:%M")
