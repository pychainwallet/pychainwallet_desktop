"""Wallet daemon. One per app. Jobs: sync, token search, chart, preview, send."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pychainlib import BroadcastUncertainError
from pychainlib.chain import ETHEREUM

from ..storage.format import WalletFileError
from . import scheduler
from ..assets import SendRequest, handler_for
from ..account.balances import RETRY_PAUSE, holdings_for, remember_account
from ..runtime.journal import log_error, log_service
from .lanes import Lanes
from ..account.portfolio import chart_key, sync_stamp
from ..session.store import WalletStore
from ..session.wallets import WalletServiceError, add_token, get_wallet, store_balance, store_transactions

if TYPE_CHECKING:
    from ..context import AppContext

HISTORY_TRIES = 2
SETTLE_PAUSE = 5.0
#: Consecutive "missing" answers before treating the transfer as failed. Silence is not an answer.
ABSENT_CHECKS = 6
FINISH_ROUNDS = 12


@dataclass(frozen=True)
class _Sync:
    path: str
    wallet: str
    account_number: int
    balances: bool = True
    history: bool = True

    @property
    def key(self) -> tuple:
        return (self.path, self.wallet, self.account_number)


@dataclass(frozen=True)
class _Preview:
    path: str
    wallet: str
    account_number: int
    row: Any
    to: str
    amount: str
    generation: int
    status_key: tuple


@dataclass(frozen=True)
class _Broadcast:
    path: str
    wallet: str
    account_number: int
    row: Any
    to: str
    generation: int
    status_key: tuple


@dataclass(frozen=True)
class _Chart:
    symbol: str
    days: int


@dataclass
class _FindToken:
    """Token search. future is the form reply. Cancel before write does not save the token."""

    path: str
    wallet: str
    account_number: int
    network: str
    query: str
    future: asyncio.Future


class WalletDaemon:
    def __init__(self, ctx: AppContext | None, store: WalletStore) -> None:
        self.ctx = ctx
        self.store = store
        self._queue: asyncio.Queue = asyncio.Queue()
        self._lanes = Lanes()
        # Strong refs: asyncio holds tasks weakly.
        self._tasks: set[asyncio.Task] = set()
        self._schedules: dict[tuple, asyncio.Task] = {}
        self._running: set[tuple] = set()
        # Retry after in-flight sync: (balances, history).
        self._again: dict[tuple, tuple[bool, bool]] = {}
        self._drafts: dict[tuple, tuple] = {}
        # Unclear send: key → explorer URL. New build on this row is blocked.
        self._unsettled: dict[tuple, str] = {}
        self._sending: set[tuple] = set()
        self._forgotten: set[tuple[str, str]] = set()
        self._charts_flying: set[tuple[str, int]] = set()
        self._loop_task: asyncio.Task | None = None

    def start(self) -> None:
        if self._loop_task is not None:
            return
        self._loop_task = self._spawn(self._loop(), "wallet-daemon")
        log_service("daemon started")

    async def stop(self) -> None:
        """Cancel schedules and tasks. Call before closing clients."""
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
        self._schedules.clear()
        self._loop_task = None
        log_service(f"daemon stopped, tasks cancelled {len(tasks)}")

    def _spawn(self, coro, name: str) -> asyncio.Task:
        task = asyncio.create_task(coro, name=name)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def slot(self, lane: str | None, gap: float = 0):
        return self._lanes.slot(lane, gap)

    def _lane(self, handler):
        return self.slot(handler.lane, self.ctx.tron_gap if handler.lane else 0)

    def watch(self, path, wallet: str, account_number: int) -> None:
        """First visit starts sync and the schedule. Later visits are no-ops."""
        key = (str(path), wallet, account_number)
        if key in self._schedules:
            log_service(f"daemon.watch already watching {Path(path).name} account {account_number}, network not started")
            return
        log_service(
            f"daemon.watch {Path(path).name} account {account_number}, "
            f"amounts every {int(scheduler.SYNC_EVERY)} s, history every {int(scheduler.HISTORY_EVERY)} s"
        )
        self._enqueue(_Sync(str(path), wallet, account_number))

        def due(balances: bool, history: bool) -> None:
            what = " and ".join(name for name, on in (("amounts", balances), ("history", history)) if on)
            log_service(f"daemon due {what} account {account_number}")
            self._enqueue(_Sync(str(path), wallet, account_number, balances, history))

        self._schedules[key] = self._spawn(
            scheduler.run_schedule(
                due,
                balances_every=lambda: scheduler.SYNC_EVERY,
                history_every=lambda: scheduler.HISTORY_EVERY,
            ),
            f"daemon-every-{account_number}",
        )

    def pause(self, path, wallet: str) -> None:
        """Drop the wallet schedule. watch() can start it again."""
        mark = (str(path), wallet)
        keys = [key for key in self._schedules if key[0] == mark[0] and key[1] == mark[1]]
        for key in keys:
            self._again.pop(key, None)
            task = self._schedules.pop(key)
            task.cancel()
        log_service(f"daemon.pause {Path(path).name} schedules {len(keys)}")

    def forget(self, path, wallet: str) -> None:
        """Drop schedules of a deleted wallet. Queued syncs skip the network."""
        mark = (str(path), wallet)
        self._forgotten.add(mark)
        keys = [key for key in self._schedules if key[0] == mark[0] and key[1] == mark[1]]
        for key in keys:
            self._again.pop(key, None)
            task = self._schedules.pop(key)
            task.cancel()
        log_service(f"daemon.forget {Path(path).name} wallet dropped, schedules {len(keys)}")

    def refresh(self, path, wallet: str, account_number: int) -> None:
        """Extra sync without shifting the schedule."""
        if (str(path), wallet, account_number) not in self._schedules:
            self.watch(path, wallet, account_number)
            return
        log_service(f"daemon.refresh account {account_number}")
        self._enqueue(_Sync(str(path), wallet, account_number))

    def preview(self, path, wallet: str, account_number: int, row, to: str, amount: str,
                generation: int, status_key: tuple) -> None:
        self._enqueue(_Preview(str(path), wallet, account_number, row, to, amount, generation, status_key))

    def broadcast(self, path, wallet: str, account_number: int, row, to: str,
                  generation: int, status_key: tuple) -> None:
        self._enqueue(_Broadcast(str(path), wallet, account_number, row, to, generation, status_key))

    def find_token(self, path, wallet: str, account_number: int, network: str, query: str,
                   future: asyncio.Future) -> None:
        """Find a token and write it if the form is still waiting."""
        self._enqueue(_FindToken(str(path), wallet, account_number, network, query, future))

    def ensure_chart(self, symbol: str, days: int = 7) -> None:
        """Queue a chart fetch. Fresh cache and in-flight requests skip the network."""
        symbol = chart_key(symbol)
        key = (symbol, days)
        if not self.ctx.portfolio.chart_needs_fetch(symbol, days):
            log_service(f"daemon.chart {symbol} {days}d still fresh or already in flight")
            return
        if key in self._charts_flying:
            log_service(f"daemon.chart {symbol} {days}d already queued")
            return
        self._charts_flying.add(key)
        self.ctx.portfolio.mark_chart_loading(symbol, days)
        log_service(f"daemon.chart queue {symbol} {days}d")
        self._enqueue(_Chart(symbol, days))

    def _enqueue(self, job) -> None:
        if isinstance(job, _Sync):
            if (job.path, job.wallet) in self._forgotten:
                log_service(f"daemon sync of account {job.account_number} not needed: wallet deleted")
                return
            if job.key in self._running:
                had = self._again.get(job.key, (False, False))
                self._again[job.key] = (had[0] or job.balances, had[1] or job.history)
                log_service(f"daemon sync of account {job.account_number} already running, retry after it")
                return
            self._running.add(job.key)
        self._queue.put_nowait(job)

    async def _loop(self) -> None:
        while True:
            job = await self._queue.get()
            self._spawn(self._run(job), "daemon-job")

    async def _run(self, job) -> None:
        handlers = {_Sync: self._sync, _Preview: self._preview,
                    _Broadcast: self._broadcast, _FindToken: self._find_token,
                    _Chart: self._chart}
        try:
            await handlers[type(job)](job)
        except asyncio.CancelledError:
            raise
        except Exception as err:
            log_error(f"daemon job failed {type(err).__name__}: {err}")

    async def _sync(self, job: _Sync) -> None:
        if (job.path, job.wallet) in self._forgotten:
            self._running.discard(job.key)
            self._again.pop(job.key, None)
            log_service(f"daemon.sync account {job.account_number} skipped: wallet deleted")
            return
        log_service(f"daemon.sync start account {job.account_number}")
        try:
            if job.balances:
                await self._balances(job)
            if job.history:
                await self._histories(job)
        finally:
            self._running.discard(job.key)
            log_service(f"daemon.sync end account {job.account_number}")
            extra = self._again.pop(job.key, None)
            if extra is not None and any(extra):
                self._enqueue(_Sync(job.path, job.wallet, job.account_number, *extra))

    def _rows(self, job, what: str):
        try:
            wallet = get_wallet(self.store, job.wallet)
        except (WalletFileError, WalletServiceError) as err:
            log_error(f"daemon {what} cannot start: {err}")
            return None, None
        rows = holdings_for(wallet.phrase, job.account_number - 1, wallet.record(job.account_number).tokens)
        return wallet, rows

    async def _balances(self, job: _Sync) -> None:
        ctx = self.ctx
        wallet, rows = self._rows(job, "balances")
        if wallet is None:
            return
        remember_account(ctx.portfolio, wallet.name, wallet.id, job.account_number, rows)
        by_key = {row.key: row for row in rows}

        def put(key: str, text: str) -> None:
            row = by_key.get(key)
            if row is not None:
                ctx.portfolio.touch(row).text = text
            ctx.portfolio.notify()

        def on_ok(row) -> None:
            asset = ctx.portfolio.find(*ctx.portfolio.row_id(row))
            if asset is None or asset.usd is None or asset.native is None:
                return
            try:
                store_balance(self.store, job.wallet, job.account_number,
                              row.key, asset.usd, asset.native, asset.synced)
            except (WalletFileError, WalletServiceError) as err:
                log_error(f"daemon balance file {row.symbol}: {err}")

        async def gate(request):
            async with self.slot("tron", ctx.tron_gap):
                return await request()

        try:
            await ctx.loader(ctx, rows, put, force=True, on_ok=on_ok, phrase=wallet.phrase,
                             account_index=job.account_number - 1, gate=gate)
        except asyncio.CancelledError:
            raise
        except Exception as err:
            log_error(f"daemon balances: {type(err).__name__}")

    async def _histories(self, job: _Sync) -> None:
        """Native rows separately; tokens as a batch per address."""
        wallet, rows = self._rows(job, "history")
        if wallet is None:
            return
        epoch = self.ctx.portfolio.epoch
        batches: dict[str, list] = {}
        tasks = []
        for row in rows:
            batch = handler_for(row).history_batch
            if batch is None:
                tasks.append(self._one_history(job, wallet.id, row, epoch))
            else:
                batches.setdefault(batch, []).append(row)
        for batch, group in batches.items():
            tasks.append(self._batch_history(job, wallet.id, batch, group, epoch))
        await asyncio.gather(*tasks)

    async def _attempts(self, label: str, tries: int, lane_handler, call):
        """call() up to tries times in the handler lane. None if all failed."""
        for attempt in range(1, tries + 1):
            try:
                async with self._lane(lane_handler):
                    return await call()
            except asyncio.CancelledError:
                raise
            except Exception as err:
                log_error(f"daemon {label} attempt {attempt}/{tries}: {type(err).__name__}")
                if attempt < tries:
                    await asyncio.sleep(RETRY_PAUSE)
        return None

    async def _one_history(self, job: _Sync, wallet_id: str, row, epoch: int) -> None:
        handler = handler_for(row)
        items = await self._attempts(f"history {row.symbol}", handler.history_tries, handler,
                                     lambda: self.ctx.history(row))
        if items is None:
            self.ctx.portfolio.mark_history_error(wallet_id, job.account_number, row.key, epoch)
            return
        self._save_history(job, wallet_id, row, list(items), epoch)

    async def _batch_history(self, job: _Sync, wallet_id: str, batch: str, rows, epoch: int) -> None:
        """One request for all tokens of the address."""
        handler = handler_for(rows[0])
        address = rows[0].address
        failed: set[str] = set()
        grouped: dict = {}
        if batch == "erc20":
            usdt = ETHEREUM.token("USDT").address
            specs = [(row.symbol, row.contract or usdt, row.decimals) for row in rows]
            answer = await self._attempts("history ERC-20", HISTORY_TRIES, handler,
                                          lambda: self.ctx.token_history(address, specs))
            if answer is not None:
                grouped = {key.lower(): value for key, value in answer[0].items()}
                failed = {item.lower() for item in answer[1]}

            def contract_of(row) -> str:
                return (row.contract or usdt).lower()
        else:
            answer = await self._attempts("history TRC-20", HISTORY_TRIES, handler,
                                          lambda: self.ctx.tron_token_history(address))
            grouped = answer or {}

            def contract_of(row) -> str:
                return row.contract or ""
        if answer is None:
            for row in rows:
                self.ctx.portfolio.mark_history_error(wallet_id, job.account_number, row.key, epoch)
            return
        for row in rows:
            if contract_of(row) in failed:
                self.ctx.portfolio.mark_history_error(wallet_id, job.account_number, row.key, epoch)
                continue
            items = list(grouped.get(contract_of(row), []))
            log_service(f"history {row.symbol} from the shared list, {len(items)}")
            self._save_history(job, wallet_id, row, items, epoch)

    def _save_history(self, job: _Sync, wallet_id: str, row, items: list, epoch: int) -> None:
        # Empty answer with a known list is treated as indexer failure.
        known = self.ctx.portfolio.history_view(wallet_id, job.account_number, row.key)
        if not items and known is not None and known.items:
            log_error(f"history {row.symbol}: empty answer, keeping {len(known.items)} records")
            return
        stamp = sync_stamp()
        self.ctx.portfolio.save_history(wallet_id, job.account_number, row.key, items, stamp, epoch)
        try:
            store_transactions(self.store, job.wallet, job.account_number, row.key, items, synced=stamp)
        except (WalletFileError, WalletServiceError) as err:
            log_error(f"daemon history file {row.symbol}: {err}")

    async def _chart(self, job: _Chart) -> None:
        """Price history. Not written to the file."""
        epoch = self.ctx.portfolio.epoch
        try:
            points = await self.ctx.chart(job.symbol, job.days)
            ready = [(int(stamp), str(price)) for stamp, price in points]
            if not ready:
                self.ctx.portfolio.save_chart_error(job.symbol, job.days, epoch)
                return
            self.ctx.portfolio.save_chart(job.symbol, job.days, ready, epoch)
        except asyncio.CancelledError:
            raise
        except Exception as err:
            log_error(f"daemon.chart {job.symbol}: {type(err).__name__}")
            self.ctx.portfolio.save_chart_error(job.symbol, job.days, epoch)
        finally:
            self._charts_flying.discard((job.symbol, job.days))

    async def _find_token(self, job: _FindToken) -> None:
        """Look up a token on Ethereum or TRON."""
        if job.future.cancelled():
            return
        network = job.network.strip().lower()
        if network in ("btc", "bitcoin"):
            self._answer(job, "err", "Bitcoin has no contract tokens")
            return
        if network not in ("eth", "ethereum", "tron", "trx"):
            self._answer(job, "err", "enter the network: eth or tron")
            return
        log_service(f"daemon.find_token account {job.account_number}")
        try:
            if network in ("tron", "trx"):
                async with self.slot("tron", self.ctx.tron_gap):
                    token = await self.ctx.clients.tron.find_token(job.query)
                stored_network = "tron"
            else:
                token = await self.ctx.clients.eth.find_token(job.query)
                stored_network = "ethereum"
            if job.future.cancelled():
                return
            add_token(self.store, job.wallet, job.account_number,
                      token.symbol, token.address, token.decimals, network=stored_network)
        except asyncio.CancelledError:
            raise
        except Exception as err:
            self._answer(job, "err", str(err))
            log_error(f"daemon.find_token: {err}")
            return
        self.refresh(job.path, job.wallet, job.account_number)
        self._answer(job, "ok", f"{token.symbol} {token.address}")

    def _answer(self, job: _FindToken, kind: str, text: str) -> None:
        if not (job.future.cancelled() or job.future.done()):
            job.future.set_result((kind, text))

    def _request(self, job, to: str, amount: str = "") -> SendRequest:
        wallet = get_wallet(self.store, job.wallet)
        return SendRequest(wallet.phrase, job.account_number, job.row, to, amount)

    async def _preview(self, job: _Preview) -> None:
        board = self.ctx.board
        handler = handler_for(job.row)
        log_service(f"daemon.preview {job.row.symbol}")
        if job.status_key in self._sending:
            board.put(job.status_key, job.generation,
                      "The previous transfer is still being sent. Wait for the answer.", failed=True)
            return
        unsettled = self._unsettled.get(job.status_key)
        if unsettled is not None:
            board.put(job.status_key, job.generation,
                      "The previous transfer is still unresolved. Building again now would be a second payment.\n"
                      f"Check {unsettled}. Preview will open again when the network answers.", failed=True)
            return
        try:
            request = self._request(job, job.to, job.amount)
            async with self._lane(handler):
                draft = await handler.preview(self.ctx, request)
        except asyncio.CancelledError:
            raise
        except Exception as err:
            board.put(job.status_key, job.generation, str(err), failed=True)
            log_error(f"daemon.preview error: {err}")
            return
        self._drafts[job.status_key] = (job.generation, handler, request, draft)
        board.put(job.status_key, job.generation, draft.text, ready=True)

    async def _settle(self, key: tuple, handler, tx_id: str, url: str) -> None:
        """Poll until an unclear send is seen or ABSENT_CHECKS misses after absent_after. Silence keeps waiting."""
        board = self.ctx.board
        started = time.monotonic()
        misses = 0
        while True:
            try:
                seen = await handler.client(self.ctx).transfer_seen(tx_id)
                if seen:
                    board.put(key, board.generation(key),
                              f"The transfer is on the network but not in a block yet. Still waiting.\n{url}")
                    text, failed = await handler.finish(self.ctx, tx_id)
                    break
            except asyncio.CancelledError:
                raise
            except Exception as err:
                log_error(f"daemon transfer check {tx_id}: {type(err).__name__}")
                seen = None
            misses = misses + 1 if seen is False else 0
            if misses >= ABSENT_CHECKS and time.monotonic() - started >= handler.absent_after:
                text = ("The network does not know this transfer: it did not go through. "
                        f"You can preview again.\n{url}")
                failed = True
                break
            await asyncio.sleep(SETTLE_PAUSE)
        self._unsettled.pop(key, None)
        board.put(key, board.generation(key), text, failed=failed)

    async def _broadcast(self, job: _Broadcast) -> None:
        board = self.ctx.board
        saved = self._drafts.get(job.status_key)
        if saved is None or saved[0] != job.generation:
            board.put(job.status_key, job.generation, "Press Preview again.", failed=True)
            return
        _generation, handler, request, draft = saved
        # Draft is sent once.
        self._drafts.pop(job.status_key, None)
        log_service(f"daemon.broadcast {job.row.symbol}")
        # Status uses the current board generation, which may have moved if Preview was pressed.
        self._sending.add(job.status_key)
        try:
            async with self._lane(handler):
                tx_hash = await handler.submit(self.ctx, request, draft)
        except asyncio.CancelledError:
            raise
        except BroadcastUncertainError as err:
            board.put(job.status_key, board.generation(job.status_key), str(err), failed=True)
            log_error(f"daemon.broadcast status unknown {err.tx_id}")
            self._unsettled[job.status_key] = err.url
            self._spawn(self._settle(job.status_key, handler, err.tx_id, err.url), "daemon-settle")
            return
        except Exception as err:
            board.put(job.status_key, board.generation(job.status_key), str(err), failed=True)
            log_error(f"daemon.broadcast error: {err}")
            return
        finally:
            self._sending.discard(job.status_key)
        generation = board.generation(job.status_key)
        url = handler.tx_url(tx_hash)
        board.put(job.status_key, generation, "Sent, waiting for the first block\n" + url)
        for _ in range(FINISH_ROUNDS):
            try:
                text, failed = await handler.finish(self.ctx, tx_hash)
            except asyncio.CancelledError:
                raise
            except Exception as err:
                # Accepted by the network; missing block or dropped link is not a revert.
                log_error(f"daemon receipt: {err}")
                board.put(job.status_key, generation,
                          f"Sent, but there is no block yet. Do not send it again: check the link.\n{url}")
                await asyncio.sleep(SETTLE_PAUSE)
                continue
            board.put(job.status_key, generation, text, failed=failed)
            return
