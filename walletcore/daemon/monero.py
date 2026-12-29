"""Monero scan daemon. One wallet at a time. Snapshot stored in wallet.dat under monero."""

from __future__ import annotations

import asyncio
import base64
import time
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

import httpx

from pychainlib import BroadcastUncertainError, ChainError, InsufficientFundsError, MoneroCore
from pychainlib.chain import MONERO, MoneroClient, MoneroDaemon, MoneroScan, monero_tx_weight, unique_monero_outputs
from pychainlib.tx import (
    build_monero_transfer,
    estimate_monero_weight,
    monero_fee_from_weight,
    select_monero_outputs,
)

from ..runtime.journal import is_dev, monero_trace_failed, prod_safe, trim_log
from ..session.store import WalletStore
from ..session.wallets import WalletServiceError, get_wallet, store_monero_scan
from ..storage.format import WalletFileError, monero_account_indexes, monero_address_count
from ..transfer.engine import fee_warning

#: Lookahead past the last listed account, matching the official wallet.
LOOKAHEAD_ACCOUNTS = 50
LOOKAHEAD_SUBADDRESSES = 200
FOLLOW_PAUSE = 180.0
#: Normal output unlocks after 10 blocks.
SPENDABLE_AGE = 10
COINBASE_UNLOCK = 60
BLOCK_SECONDS = 120
RESEND_WAIT = SPENDABLE_AGE * BLOCK_SECONDS
SETTLE_PAUSE = 5.0
ABSENT_CHECKS = 6
RETRY_PAUSE = 8.0
#: Blocks before the created-day height so timezone and day rounding do not hide the first receipt.
DATE_MARGIN_BLOCKS = 720


@dataclass
class MoneroSyncStatus:
    """Scan status for the screen. No secrets."""

    wallet_id: str | None = None
    running: bool = False
    scanned: int = 0
    tip: int = 0
    restore_height: int = 0
    error: str | None = None
    caught_up: bool = False
    synced: bool = False

    @property
    def remaining(self) -> int:
        if self.tip <= 0:
            return 0
        return max(0, self.tip - self.scanned)

    @property
    def done(self) -> int:
        """Blocks scanned in this restore span."""
        if self.tip <= 0:
            return 0
        origin = max(self.restore_height, 0)
        return max(0, min(self.scanned, self.tip) - origin)

    @property
    def span(self) -> int:
        if self.tip <= 0:
            return 1
        origin = max(self.restore_height, 0)
        return max(self.tip - origin, 1)


@dataclass
class _LiveScan:
    scan: MoneroScan | None = None
    balances: dict[int, str] = field(default_factory=dict)
    history: list[dict] = field(default_factory=list)


class MoneroWalletDaemon:
    """One Monero scan per app. Log: logs/monerod.log."""

    def __init__(self, store: WalletStore, path: Path) -> None:
        self.store = store
        self.path = Path(path)
        self.status = MoneroSyncStatus()
        self._live = _LiveScan()
        # Parsed snapshot cache: (wallet_id, raw, scan).
        self._parsed: tuple[str, str, MoneroScan] | None = None
        self._task: asyncio.Task | None = None
        self._http: httpx.AsyncClient | None = None
        self._client: MoneroClient | None = None
        self._generation = 0
        self._lookahead_accounts = 0
        self._lookahead_subaddresses = 0
        self._last_send: dict[tuple[str, int], float] = {}
        self._draft: tuple | None = None
        self._board = None
        self._unsettled: dict[tuple[str, int], tuple] = {}
        self._settle_task: asyncio.Task | None = None
        self._log_path = self.path.parent / "logs" / "monerod.log"
        trim_log(self._log_path)

    def bind_board(self, board) -> None:
        """Bind the transfer status board."""
        self._board = board

    def log(self, text: str, *, error: bool = False) -> None:
        """Log line. Snapshot, phrase, and keys are not written. PROD keeps error=True only."""
        if not is_dev() and not error:
            return
        self._write_log(prod_safe(text) if not is_dev() else text)

    def _library_trace(self, text: str) -> None:
        """Library trace. PROD keeps failed requests only."""
        if is_dev():
            self.log(text)
            return
        if monero_trace_failed(text):
            self.log(text, error=True)

    def _write_log(self, text: str) -> None:
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%H:%M:%S")
        line = " ".join(str(text).split())
        if len(line) > 500:
            line = line[:500] + " …"
        with self._log_path.open("a", encoding="utf-8") as handle:
            handle.write(f"{stamp} {line}\n")

    def busy_wallet(self) -> str | None:
        if self.status.running:
            return self.status.wallet_id
        return None

    def has_scan(self, wallet_id: str) -> bool:
        if self._live.scan is not None and self.status.wallet_id == wallet_id:
            return True
        return self._cached_scan(wallet_id) is not None

    def balances_for(self, wallet_id: str) -> dict[int, str]:
        if self._live.scan is None or self.status.wallet_id != wallet_id:
            cached = self._cached_scan(wallet_id)
            if cached is None:
                return {}
            return _balances(cached)
        return dict(self._live.balances)

    def unlocked_for(self, wallet_id: str) -> dict[int, str]:
        """Unlocked amounts. Locked outputs omitted."""
        scan = self._scan_of(wallet_id)
        if scan is None:
            return {}
        return _unlocked(scan)

    def history_for(self, wallet_id: str) -> list[dict]:
        if self._live.scan is None or self.status.wallet_id != wallet_id:
            cached = self._cached_scan(wallet_id)
            if cached is None:
                return []
            return _history(cached)
        return list(self._live.history)

    def public_outputs(self, wallet_id: str) -> list[dict]:
        """Outputs without secrets."""
        scan = self._scan_of(wallet_id)
        if scan is None:
            return []
        rows = []
        for item in scan.outputs:
            rows.append({
                "tx_hash": item.tx_hash,
                "height": item.height,
                "amount": item.amount,
                "account": item.account,
                "subaddress": item.subaddress,
                "address": item.address,
                "spent": item.spent,
                "confirmed": item.confirmed,
                "timestamp": item.timestamp,
                "spent_tx_hash": item.spent_tx_hash,
                "spent_height": item.spent_height,
                "spent_timestamp": item.spent_timestamp,
                "spent_fee": item.spent_fee,
            })
        return rows

    def _scan_of(self, wallet_id: str) -> MoneroScan | None:
        if self._live.scan is not None and self.status.wallet_id == wallet_id:
            return self._live.scan
        return self._cached_scan(wallet_id)

    def send_ready(self, wallet_id: str) -> bool:
        """True when this wallet's scan has caught up."""
        return (
            self.status.running
            and self.status.wallet_id == wallet_id
            and self.status.synced
            and self._client is not None
            and self._client.scan is not None
        )

    async def preview_transfer(self, wallet_id: str, account: int, to: str, amount: int | None) -> str:
        """Build preview. amount None sweeps unlocked funds minus fee. Does not broadcast."""
        if not self.send_ready(wallet_id):
            raise WalletServiceError("Please connect and wait for synchronization")
        client = self._client
        scan = client.scan
        if scan is None:
            raise WalletServiceError("Please connect and wait for synchronization")
        held = self.unresolved_text(wallet_id, account)
        if held:
            raise WalletServiceError(held)
        sweep = amount is None
        self.log(f"preview account={account} amount={'max' if sweep else amount}")
        try:
            signed, amount = await self._build_signed(client, wallet_id, account, to, amount, scan)
        except WalletServiceError as err:
            self._draft = None
            self.log(f"preview failed {err}", error=True)
            raise
        except ChainError as err:
            self._draft = None
            self.log(f"preview failed {err}", error=True)
            raise WalletServiceError(str(err)) from err
        self._draft = (wallet_id, account, to, amount, signed, sweep)
        text = _describe_send(to, amount, signed.fee, signed.change)
        self.log(f"preview ready fee={signed.fee} change={signed.change}")
        return text

    def draft_ready(self, wallet_id: str, account: int) -> bool:
        """True if this account has a draft in memory."""
        draft = self._draft
        return draft is not None and draft[0] == wallet_id and draft[1] == account

    async def send_transfer(self, wallet_id: str, account: int, to: str, amount: int | None) -> str:
        """Broadcast the Preview draft. Empty to and amount confirm the same draft."""
        if not self.send_ready(wallet_id):
            raise WalletServiceError("Please connect and wait for synchronization")
        held = self.unresolved_text(wallet_id, account)
        if held:
            raise WalletServiceError(held)
        draft = self._draft
        if draft is None or draft[0] != wallet_id or draft[1] != account:
            raise WalletServiceError("Press Preview again")
        if to or amount is not None:
            if draft[2] != to:
                raise WalletServiceError("Press Preview again")
            if amount is None:
                if not draft[5]:
                    raise WalletServiceError("Press Preview again")
            elif draft[3] != amount:
                raise WalletServiceError("Press Preview again")
        client = self._client
        signed = draft[4]
        self.log(f"send account={account} amount={draft[3]}")
        try:
            txid = await client.broadcast(signed)
        except BroadcastUncertainError as err:
            tx_hash = err.tx_id or signed.tx_hash
            self._hold_unsettled(wallet_id, account, signed, tx_hash, err.url or MONERO.tx_url(tx_hash))
            self.log(f"send unresolved {tx_hash}", error=True)
            raise WalletServiceError(str(err)) from err
        except ChainError as err:
            self.log(f"send failed {err}", error=True)
            raise WalletServiceError(str(err)) from err
        if not txid:
            txid = signed.tx_hash
        await client.apply_sent(signed)
        if client.scan is not None:
            self._remember(wallet_id, client.scan)
            try:
                self._save(wallet_id, client.scan)
            except WalletFileError as err:
                # Broadcast already succeeded; disk error is not a failed send.
                self.log(f"send saved only in memory: {err}", error=True)
        self._last_send[(wallet_id, account)] = time.time()
        self._draft = None
        self.log(f"send done {txid}")
        return txid

    def unresolved_text(self, wallet_id: str, account: int) -> str:
        """Unresolved-send text. Empty if clear."""
        held = self._unsettled.get((wallet_id, account))
        if held is None:
            return ""
        return (
            "The previous transfer is still unresolved. Building again now would be a second payment.\n"
            f"Check {held[3]}. Preview will open again when the network answers."
        )

    def _hold_unsettled(self, wallet_id: str, account: int, signed, tx_hash: str, url: str) -> None:
        """Hold an unresolved send and poll the node."""
        key = (wallet_id, account, "xmr")
        self._unsettled[(wallet_id, account)] = (wallet_id, account, signed, url, tx_hash, key)
        self._publish(key, self.unresolved_text(wallet_id, account), failed=True)
        self._resume_settle()

    def _resume_settle(self) -> None:
        if not self._unsettled or self._client is None:
            return
        if self._settle_task is not None and not self._settle_task.done():
            return
        self._settle_task = asyncio.create_task(self._settle_loop(), name="monero-settle")

    async def _settle_loop(self) -> None:
        """Poll unresolved sends. New build stays closed until the outcome is known."""
        while self._unsettled:
            client = self._client
            if client is None:
                return
            for account_key, held in list(self._unsettled.items()):
                try:
                    await self._settle_one(client, held)
                except asyncio.CancelledError:
                    raise
                except Exception as err:
                    self.log(f"settle {held[4]}: {type(err).__name__}", error=True)
            if self._unsettled:
                await asyncio.sleep(SETTLE_PAUSE)

    async def _settle_one(self, client: MoneroClient, held: tuple) -> None:
        wallet_id, account, signed, url, tx_hash, key = held[:6]
        seen = await client.transfer_seen(tx_hash)
        if seen is True:
            await self._finish_sent(client, wallet_id, account, signed, tx_hash)
            self._unsettled.pop((wallet_id, account), None)
            self._publish(key, f"Sent\n{tx_hash}\n{url}")
            self.log(f"settle found {tx_hash}")
            return
        spent = await client.inputs_spent(signed)
        if spent is True:
            client._mark_spent(signed)
            if client.scan is not None:
                self._remember(wallet_id, client.scan)
                self._save(wallet_id, client.scan)
            self._unsettled.pop((wallet_id, account), None)
            self._draft = None
            self._publish(
                key,
                "The inputs of this transfer are already spent. Check the hash before sending again.\n"
                f"{tx_hash}\n{url}",
                failed=True,
            )
            self.log(f"settle inputs spent {tx_hash}", error=True)
            return
        if seen is False and spent is False:
            misses = int(held[6]) if len(held) > 6 else 0
            misses += 1
            if misses >= ABSENT_CHECKS:
                self._unsettled.pop((wallet_id, account), None)
                self._publish(
                    key,
                    "The network does not know this transfer: it did not go through. You can preview again.\n"
                    f"{tx_hash}\n{url}",
                    failed=True,
                )
                self.log(f"settle absent {tx_hash}", error=True)
                return
            self._unsettled[(wallet_id, account)] = (wallet_id, account, signed, url, tx_hash, key, misses)
            return
        if len(held) > 6:
            self._unsettled[(wallet_id, account)] = held[:6]

    async def _finish_sent(self, client: MoneroClient, wallet_id: str, account: int, signed, tx_hash: str) -> None:
        await client.apply_sent(signed)
        if client.scan is not None:
            self._remember(wallet_id, client.scan)
            self._save(wallet_id, client.scan)
        self._last_send[(wallet_id, account)] = time.time()
        self._draft = None
        self.log(f"send done {tx_hash}")

    def _publish(self, key: tuple, text: str, failed: bool = False) -> None:
        board = self._board
        if board is None or not text:
            return
        board.put(key, board.generation(key), text, failed=failed)

    async def _build_signed(self, client: MoneroClient, wallet_id: str, account: int,
                            to: str, amount: int | None, scan: MoneroScan):
        """Build from the current snapshot. amount None spends all spendable outputs."""
        fees = await client.get_fee_estimate()
        fee_per_byte = int(fees.get("fee") or fees.get("fee_per_byte") or 0)
        mask = int(fees.get("quantization_mask") or 10000)
        if fee_per_byte <= 0:
            raise ChainError("the node did not return a Monero fee")
        sweep = amount is None
        spendable = _spendable(scan, account)
        total = sum(item.amount for item in spendable)
        inputs = len(spendable) if sweep and spendable else 1
        fee = monero_fee_from_weight(estimate_monero_weight(inputs, 2), fee_per_byte, mask)
        signed = None
        for _ in range(8):
            if sweep:
                if total <= fee:
                    raise WalletServiceError(
                        self._funds_problem(wallet_id, account, scan, max(total, 1), fee)
                        or "Not enough unlocked funds"
                    )
                amount = total - fee
            problem = self._funds_problem(wallet_id, account, scan, amount, fee)
            if problem:
                raise WalletServiceError(problem)
            try:
                chosen = select_monero_outputs(list(scan.outputs), amount, fee, account=account)
            except InsufficientFundsError:
                raise WalletServiceError(self._funds_problem(wallet_id, account, scan, amount, fee) or "Not enough unlocked funds") from None
            sources = await client.sources_for(chosen)
            signed = build_monero_transfer(client.core, sources, to, amount, fee=fee, account=account)
            weight = monero_tx_weight(signed.blob)
            needed = monero_fee_from_weight(weight, fee_per_byte, mask)
            if needed == fee:
                return signed, amount
            fee = needed
        if signed is None:
            raise ChainError("could not settle the Monero transfer fee")
        return signed, amount

    def _funds_problem(self, wallet_id: str, account: int, scan: MoneroScan, amount: int, fee: int) -> str | None:
        """Funds error, or wait text if locked outputs remain."""
        unlocked = sum(
            item.amount for item in scan.outputs
            if item.account == account and not item.spent and item.unlocked
        )
        if unlocked >= amount + fee:
            return None
        locked = any(
            item.account == account and not item.spent and not item.unlocked
            for item in scan.outputs
        )
        if locked:
            return self._wait_to_send(wallet_id, account, scan, amount + fee - unlocked)
        started = self._last_send.get((wallet_id, account))
        if started is not None:
            left = max(0, RESEND_WAIT - int(time.time() - started))
            if left > 0:
                return _wait_text(left)
        if unlocked <= 0:
            return "Not enough funds"
        return "Not enough unlocked funds"

    def _wait_to_send(self, wallet_id: str, account: int, scan: MoneroScan, missing: int) -> str:
        """Wait text until missing amount unlocks."""
        locked = [
            item for item in scan.outputs
            if item.account == account and not item.spent and not item.unlocked
        ]
        waiting = []
        for item in locked:
            age = COINBASE_UNLOCK if item.coinbase else SPENDABLE_AGE
            if item.height is None:
                blocks = age
            elif item.height > scan.height:
                return "Please wait until the new outputs unlock"
            else:
                blocks = max(0, item.height + age - scan.height)
            waiting.append((blocks, item.amount))
        waiting.sort()
        gathered = 0
        blocks = waiting[-1][0] if waiting else SPENDABLE_AGE
        for item_blocks, item_amount in waiting:
            gathered += item_amount
            blocks = item_blocks
            if gathered >= missing:
                break
        seconds = blocks * BLOCK_SECONDS
        if seconds <= 0:
            return "Please wait until the new outputs unlock"
        return _wait_text(seconds)

    def connect(self, wallet_id: str, *, replace: bool = False) -> str:
        """Start scan. Returns started, already, or busy."""
        current = self.busy_wallet()
        if current == wallet_id:
            self.log(f"connect {wallet_id}: already running")
            return "already"
        if current is not None and not replace:
            self.log(f"connect {wallet_id}: busy with {current}")
            return "busy"
        if current is not None:
            self.log(f"connect {wallet_id}: stop {current}")
            self._cancel()
        self._generation += 1
        generation = self._generation
        self.status = MoneroSyncStatus(wallet_id=wallet_id, running=True)
        self._live = _LiveScan()
        self._draft = None
        self._lookahead_accounts = 0
        self._lookahead_subaddresses = 0
        self.log(f"connect {wallet_id}: start")
        self._task = asyncio.create_task(self._run(wallet_id, generation), name="monero-daemon")
        self._resume_settle()
        return "started"

    async def stop(self) -> None:
        self.log("stop")
        self._cancel()
        if self._task is not None:
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None
        if self._settle_task is not None and not self._settle_task.done():
            self._settle_task.cancel()
            await asyncio.gather(self._settle_task, return_exceptions=True)
        self._settle_task = None
        await self._close_client()
        if self._live.scan is not None and self.status.wallet_id:
            self._save(self.status.wallet_id, self._live.scan)
        self.status.running = False
        self.status.caught_up = False
        self.status.synced = False
        self._draft = None

    def _cancel(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()

    async def _run(self, wallet_id: str, generation: int) -> None:
        http: httpx.AsyncClient | None = None
        client: MoneroClient | None = None
        try:
            wallet = get_wallet(self.store, wallet_id)
            if not wallet.created:
                raise RuntimeError("wallet has no created date")
            core = MoneroCore.from_mnemonic(wallet.phrase)
            self.log(f"wallet {wallet.name}: open core, created={wallet.created}")
            scan = self._cached_scan(wallet_id)
            if scan is not None:
                self._remember(wallet_id, scan)
                self._lookahead_accounts = scan.lookahead_accounts
                self._lookahead_subaddresses = scan.lookahead_subaddresses
                self.log(f"cache hit height={scan.height} restore={scan.restore_height}")
            http = httpx.AsyncClient(timeout=120.0)
            self._http = http
            stored = wallet.monero.get("restore_height")
            stored_ok = isinstance(stored, int) and not isinstance(stored, bool) and stored >= 0
            from_date = wallet.monero.get("restore_from_date") is True
            if from_date or (scan is None and not stored_ok):
                restore = await self._restore_height(wallet.created)
            elif scan is not None:
                restore = stored if stored_ok else scan.restore_height
            else:
                restore = stored
                self.log(f"restore_height from file={restore}")
            # Different restore_height requires a new pass.
            if scan is not None and scan.restore_height != restore:
                self.log(
                    f"restore changed {scan.restore_height} -> {restore}, rescan from restore_height"
                )
                scan = None
            self.status.restore_height = restore
            if scan is not None:
                self.status.scanned = scan.height
            self.log(f"restore_height={restore}")
            client = MoneroClient(
                core, MONERO, scan=scan, client=http, trace=self._library_trace,
            )
            self._client = client
            self._resume_settle()
            while True:
                try:
                    wallet = get_wallet(self.store, wallet_id)
                    accounts, subaddresses = self._window(wallet_id, client.scan)
                    if client.scan is not None and (
                        client.scan.lookahead_accounts < accounts
                        or client.scan.lookahead_subaddresses < subaddresses
                    ):
                        # Wider lookahead needs a rescan from restore_height.
                        self.log(
                            f"lookahead grew "
                            f"{client.scan.lookahead_accounts}x{client.scan.lookahead_subaddresses} -> "
                            f"{accounts}x{subaddresses}, rescan from restore_height"
                        )
                        restore = self.status.restore_height or client.scan.restore_height
                        await client.aclose()
                        client = MoneroClient(
                            core, MONERO, client=http, trace=self._library_trace,
                        )
                        self._client = client
                        continue
                    self.log(
                        f"refresh lookahead_accounts={accounts} "
                        f"lookahead_subaddresses={subaddresses} "
                        f"has_scan={client.scan is not None}"
                    )
                    fresh = await client.refresh(
                        restore_height=None if client.scan is not None else restore,
                        lookahead_accounts=accounts,
                        lookahead_subaddresses=subaddresses,
                        on_progress=self._progress,
                        on_checkpoint=lambda partial, wid=wallet_id: self._checkpoint(wid, partial),
                    )
                    previous = self._live.scan if self.status.wallet_id == wallet_id else None
                    if previous is None:
                        previous = self._cached_scan(wallet_id)
                    if previous is not None and fresh.height < previous.height:
                        # Do not accept a chain below the snapshot.
                        client._scan = previous
                        self.log(
                            f"keep scan height={previous.height}, skip height={fresh.height}"
                        )
                        raise ChainError(
                            f"the node returned a chain below the snapshot: {fresh.height} < {previous.height}"
                        )
                    self._remember(wallet_id, fresh)
                    self._save(wallet_id, fresh)
                    grown_accounts, grown_subs = self._needed_window(wallet_id, fresh)
                    if grown_accounts > accounts or grown_subs > subaddresses:
                        # New addresses need a rescan. Disk snapshot stays until the new pass catches up.
                        self._lookahead_accounts = grown_accounts
                        self._lookahead_subaddresses = grown_subs
                        self.log(
                            f"lookahead grew {accounts}x{subaddresses} -> "
                            f"{grown_accounts}x{grown_subs}, rescan from restore_height"
                        )
                        await client.aclose()
                        client = MoneroClient(
                            core, MONERO, client=http, trace=self._library_trace,
                        )
                        self._client = client
                        restore = self.status.restore_height or fresh.restore_height
                        continue
                    tip = fresh.height
                    self.status.scanned = tip
                    self.status.tip = max(self.status.tip, tip)
                    self.status.caught_up = True
                    self.status.synced = True
                    self.status.error = None
                    self.log(f"caught up height={tip}")
                    await asyncio.sleep(FOLLOW_PAUSE)
                    self.status.caught_up = False
                except asyncio.CancelledError:
                    raise
                except Exception as err:
                    # Network drop: wait and retry.
                    self.status.error = type(err).__name__
                    self.status.caught_up = False
                    self.log(f"retry {wallet_id}: {type(err).__name__}: {err}", error=True)
                    await asyncio.sleep(RETRY_PAUSE)
        except asyncio.CancelledError:
            self.log(f"cancelled {wallet_id}")
            raise
        except Exception as err:
            self.status.error = type(err).__name__
            self.status.running = False
            self.log(f"failed {wallet_id}: {type(err).__name__}: {err}", error=True)
        finally:
            if client is not None:
                await client.aclose()
            if http is not None:
                await http.aclose()
            if generation == self._generation:
                self._client = None
                self._http = None
                self.status.running = False

    def _progress(self, scanned: int, tip: int) -> None:
        self.status.scanned = scanned
        self.status.tip = tip
        self.status.caught_up = False
        self.log(f"progress scanned={scanned} tip={tip} left={max(0, tip - scanned)}")

    async def _restore_height(self, created: str) -> int:
        """First block of the created day, minus DATE_MARGIN_BLOCKS."""
        day, month, year = (int(part) for part in created.split("."))
        target = int(datetime(year, month, day).timestamp())
        node = MoneroDaemon(MONERO.daemon_urls, client=self._http, trace=self._library_trace)
        try:
            info = await node.get_info()
            tip = int(info["height"]) - 1
            self.log(f"date search created={created} target={target} tip={tip}")
            low, high = 0, max(tip, 0)
            while low < high:
                mid = (low + high) // 2
                stamp = await self._block_time(node, mid)
                self.log(f"date search height={mid} timestamp={stamp}")
                if stamp < target:
                    low = mid + 1
                else:
                    high = mid
            height = max(0, low - DATE_MARGIN_BLOCKS)
            self.log(f"date search result={height}")
            return height
        finally:
            await node.aclose()

    async def _block_time(self, node: MoneroDaemon, height: int) -> int:
        block = await node.get_block(height)
        header = block.get("block_header") if isinstance(block, dict) else None
        stamp = (header or {}).get("timestamp") if isinstance(header, dict) else None
        if not isinstance(stamp, int):
            raise RuntimeError(f"block {height} has no timestamp")
        return stamp

    def _window(self, wallet_id: str, scan: MoneroScan | None) -> tuple[int, int]:
        wallet = get_wallet(self.store, wallet_id)
        listed = monero_account_indexes(wallet)
        listed_count = (max(listed) + 1) if listed else 1
        accounts = listed_count + LOOKAHEAD_ACCOUNTS
        subaddresses = LOOKAHEAD_SUBADDRESSES
        for index in listed:
            subaddresses = max(subaddresses, monero_address_count(wallet, index))
        if scan is not None:
            accounts = max(accounts, scan.lookahead_accounts)
            subaddresses = max(subaddresses, scan.lookahead_subaddresses)
        accounts = max(accounts, self._lookahead_accounts)
        subaddresses = max(subaddresses, self._lookahead_subaddresses)
        return accounts, subaddresses

    def _needed_window(self, wallet_id: str, scan: MoneroScan) -> tuple[int, int]:
        """Lookahead from the farthest found account and subaddress."""
        accounts, subaddresses = self._window(wallet_id, scan)
        highest_account = -1
        highest_sub = 0
        for item in scan.outputs:
            highest_account = max(highest_account, item.account)
            highest_sub = max(highest_sub, item.subaddress)
        if highest_account >= accounts:
            accounts = highest_account + 1 + LOOKAHEAD_ACCOUNTS
        if highest_sub >= subaddresses:
            subaddresses = highest_sub + 1 + LOOKAHEAD_SUBADDRESSES
        if accounts > self._window(wallet_id, scan)[0] or subaddresses > self._window(wallet_id, scan)[1]:
            self.log(
                f"window edge account={highest_account} subaddress={highest_sub} "
                f"need={accounts}x{subaddresses}"
            )
        return accounts, subaddresses

    def _cached_scan(self, wallet_id: str) -> MoneroScan | None:
        wallet = get_wallet(self.store, wallet_id)
        raw = wallet.monero.get("scan")
        if not isinstance(raw, str) or not raw:
            return None
        if self._parsed is not None and self._parsed[0] == wallet_id and self._parsed[1] == raw:
            return self._parsed[2]
        try:
            scan = MoneroScan.from_bytes(base64.b64decode(raw))
        except Exception as err:
            self.log(f"cache unreadable {type(err).__name__}", error=True)
            return None
        core = MoneroCore.from_mnemonic(wallet.phrase)
        if scan.primary_address != core.account(0).address:
            self.log("cache belongs to another wallet", error=True)
            return None
        unique = tuple(unique_monero_outputs(scan.outputs))
        if len(unique) != len(scan.outputs):
            self.log(f"duplicate outputs {len(scan.outputs)} -> {len(unique)}", error=True)
            scan = replace(scan, outputs=unique)
        self._parsed = (wallet_id, raw, scan)
        return scan

    def note_restore_height(self, wallet_id: str, height: int) -> None:
        """Update restore height on live scan and status."""
        if self.status.wallet_id == wallet_id:
            self.status.restore_height = height
        if self._live.scan is not None and self.status.wallet_id == wallet_id:
            self._remember(wallet_id, replace(self._live.scan, restore_height=height))
            self.log(f"restore_height updated {height}")
        if self._client is not None and self._client.scan is not None and self.status.wallet_id == wallet_id:
            self._client._scan = replace(self._client.scan, restore_height=height)

    def _checkpoint(self, wallet_id: str, scan: MoneroScan) -> None:
        """Save snapshot after a parsed batch."""
        scan = self._with_restore(wallet_id, scan)
        if self._keep_previous(wallet_id, scan):
            return
        self._remember(wallet_id, scan)
        self._save(wallet_id, scan)
        self.log(f"checkpoint height={scan.height} outputs={len(scan.outputs)}")

    def _keep_previous(self, wallet_id: str, scan: MoneroScan) -> bool:
        """True if a lower-height snapshot should not overwrite a finished one."""
        previous = self._cached_scan(wallet_id)
        live = self._live.scan if self.status.wallet_id == wallet_id else None
        if live is not None and (previous is None or live.height > previous.height):
            previous = live
        if previous is None or scan.height >= previous.height:
            return False
        self.log(
            f"keep scan height={previous.height} lookahead="
            f"{previous.lookahead_accounts}x{previous.lookahead_subaddresses}, "
            f"skip height={scan.height}"
        )
        return True

    def _with_restore(self, wallet_id: str, scan: MoneroScan) -> MoneroScan:
        """Apply the saved restore height onto a library checkpoint."""
        wallet = next((item for item in self.store.load() if item.id == wallet_id), None)
        if wallet is None:
            return scan
        if wallet.monero.get("restore_from_date") is True:
            if self.status.wallet_id == wallet_id and scan.restore_height != self.status.restore_height:
                return replace(scan, restore_height=self.status.restore_height)
            return scan
        stored = wallet.monero.get("restore_height")
        if (
            isinstance(stored, int)
            and not isinstance(stored, bool)
            and stored >= 0
            and scan.restore_height != stored
        ):
            return replace(scan, restore_height=stored)
        return scan

    def _remember(self, wallet_id: str, scan: MoneroScan) -> None:
        scan = self._with_restore(wallet_id, scan)
        self.status.wallet_id = wallet_id
        self._live = _LiveScan(scan, _balances(scan), _history(scan))

    def _save(self, wallet_id: str, scan: MoneroScan) -> None:
        scan = self._with_restore(wallet_id, scan)
        if self._keep_previous(wallet_id, scan):
            return
        packed = base64.b64encode(scan.to_bytes()).decode("ascii")
        store_monero_scan(
            self.store, wallet_id, packed, scan.height, restore_height=scan.restore_height,
        )
        self.log(f"saved scan height={scan.height} outputs={len(scan.outputs)}")

    async def _close_client(self) -> None:
        client, self._client = self._client, None
        http, self._http = self._http, None
        if client is not None:
            await client.aclose()
        if http is not None:
            await http.aclose()


def _balances(scan: MoneroScan) -> dict[int, str]:
    totals: dict[int, int] = {}
    for item in scan.outputs:
        if item.spent:
            continue
        totals[item.account] = totals.get(item.account, 0) + item.amount
    return {account: _xmr(amount) for account, amount in totals.items()}


def _unlocked(scan: MoneroScan) -> dict[int, str]:
    totals: dict[int, int] = {}
    for item in scan.outputs:
        if item.spent or not item.unlocked:
            continue
        totals[item.account] = totals.get(item.account, 0) + item.amount
    return {account: _xmr(amount) for account, amount in totals.items()}


def _spendable(scan: MoneroScan, account: int) -> list:
    """Unlocked, unspent outputs that already have a global_index."""
    return [
        item for item in scan.outputs
        if item.account == account and not item.spent and item.unlocked and item.global_index is not None
    ]


def _history(scan: MoneroScan) -> list[dict]:
    rows = []
    for item in scan.transfers():
        rows.append({
            "tx_hash": item.tx_hash,
            "height": item.height,
            "received": _xmr(item.received),
            "spent": _xmr(item.spent),
            "fee": _xmr(item.fee),
            "timestamp": item.timestamp,
            "confirmed": item.confirmed,
        })
    return rows


def _describe_send(to: str, amount: int, fee: int, change: int) -> str:
    """Preview text. No keys."""
    lines = [
        f"To:                   {to}",
        f"Amount:               {_xmr(amount)} XMR",
        f"Fee:                  {_xmr(fee)} XMR",
    ]
    if change > 0:
        lines.append(f"Change:               {_xmr(change)} XMR")
    else:
        lines.append("No change.")
    warning = fee_warning(fee, amount)
    if warning:
        lines.append(warning)
    return "\n".join(lines)


def _wait_text(seconds: int) -> str:
    if seconds < 60:
        unit = "second" if seconds == 1 else "seconds"
        return f"Please wait {seconds} {unit} before sending again"
    minutes = (seconds + 59) // 60
    unit = "minute" if minutes == 1 else "minutes"
    return f"Please wait {minutes} {unit} before sending again"


def _xmr(amount: int) -> str:
    whole, frac = divmod(amount, 10**12)
    return f"{whole}.{frac:012d}"
