"""WalletCore: the only UI entry point. Phrase stays in the core except create, wallet_phrase, and Monero export."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from pychainlib import MoneroCore, SealError, is_valid_address
from pychainlib.chain import BITCOIN, BSC, ETHEREUM, MONERO, TRON, usd_prices

from .account.balances import (
    Holding,
    apply_order,
    apply_saved,
    cell_columns,
    holdings_for,
    remember_account,
    shown_amounts,
)
from .account.totals import PENDING, format_usd_total, total_from_record
from .account.btc_scan import branch_cards, format_branches
from .account.history import history_cards, monero_account_cards, render_history
from .account.portfolio import ChartView
from .assets import SendForm, handler_for
from .context import AppContext
from .daemon.daemon import WalletDaemon
from .daemon.monero import MoneroSyncStatus, MoneroWalletDaemon
from .runtime.journal import log_error, log_service
from .runtime.net_health import NetWatch
from .paths import archive_wallet_file
from .session.store import WalletStore
from .session.vault import create_file, open_file
from .session.wallets import (
    WalletServiceError,
    add_account,
    add_monero_account,
    add_monero_address,
    create_wallet,
    delete_wallet,
    ensure_monero_accounts,
    get_wallet,
    import_wallet,
    load_wallets,
    monero_settings,
    move_token_top,
    remove_token,
    rename_wallet,
    store_last_account,
    update_monero_settings,
)
from .storage.format import monero_account_indexes, monero_address_count
from .storage.format import Wallet, WalletFileError
from .transfer.engine import plain_amount


@dataclass(frozen=True)
class WalletCard:
    """List row. No phrase."""

    id: str
    name: str
    accounts: int
    last_account: int


@dataclass(frozen=True)
class AccountView:
    """Account screen snapshot. No network."""

    wallet_id: str
    name: str
    accounts: int
    account_number: int
    rows: list[Holding]
    amounts: dict[str, tuple[str, str]]
    total_usd: str


@dataclass(frozen=True)
class MoneroAccountRow:
    """One Monero account row. No secrets."""

    index: int
    title: str
    address: str
    balance: str


@dataclass(frozen=True)
class MoneroView:
    """Monero accounts screen. Balance is "..." until a scan exists."""

    wallet_id: str
    name: str
    accounts: list[MoneroAccountRow]
    history: list[dict]
    sync: MoneroSyncStatus


@dataclass(frozen=True)
class MoneroAddressRow:
    """One account address. index 0 is primary."""

    index: int
    title: str
    address: str


@dataclass(frozen=True)
class MoneroAccountView:
    """One Monero account. No phrase or keys."""

    wallet_id: str
    account: int
    title: str
    address: str
    balance: str
    addresses: list[MoneroAddressRow]
    history_items: list[dict]


@dataclass(frozen=True)
class AssetView:
    """Asset screen snapshot from memory."""

    usd: str
    native: str
    address: str
    synced: str | None
    branches: str | None
    history: str
    copy_amount: str | None
    history_items: list[dict]
    chart: ChartView | None
    market_price: str | None
    market_change: str | None
    branch_items: list[dict]


class WalletCore:
    """Wallet of one file."""

    def __init__(self, path: Path, *, context: AppContext | None = None,
                 store: WalletStore | None = None) -> None:
        self.path = Path(path)
        self.store = store or WalletStore(self.path)
        self.ctx = context or AppContext()
        self.daemon = WalletDaemon(self.ctx, self.store)
        self.monero_daemon = MoneroWalletDaemon(self.store, self.path)
        self.monero_daemon.bind_board(self.ctx.board)
        self.net_watch = NetWatch(self.ctx.health)

    def file_exists(self) -> bool:
        return self.path.exists()

    def park_wallet(self) -> Path:
        """Move the current file to trash without reading bytes."""
        destination = archive_wallet_file(self.path)
        log_service(f"wallet parked {destination.name}")
        return destination

    def create_file(self, password: str) -> None:
        try:
            create_file(self.store, password)
        except SealError as err:
            raise WalletFileError(str(err)) from err

    def open_file(self, secret: str) -> None:
        try:
            open_file(self.store, secret)
        except SealError as err:
            raise WalletFileError(str(err)) from err

    def list_wallets(self) -> list[WalletCard]:
        return [
            WalletCard(wallet.id, wallet.name, wallet.accounts, wallet.last_account)
            for wallet in load_wallets(self.store)
        ]

    def create_wallet(self, name: str, words_raw: str = "12") -> tuple[str, str]:
        """New 12-word phrase and id. Phrase is not logged."""
        return create_wallet(self.store, name, words_raw)

    def import_wallet(self, name: str, phrase_raw: str, created_raw: str = "") -> str:
        return import_wallet(self.store, name, phrase_raw, created_raw)

    def rename_wallet(self, wallet_id: str, name: str) -> None:
        rename_wallet(self.store, wallet_id, name)

    def delete_wallet(self, wallet_id: str) -> None:
        delete_wallet(self.store, wallet_id)
        self.daemon.forget(self.path, wallet_id)

    def wallet_phrase(self, wallet_id: str) -> str:
        """Wallet phrase. Not logged."""
        wallet = get_wallet(self.store, wallet_id)
        log_service(f"wallet phrase {wallet.name}")
        return wallet.phrase

    def add_account(self, wallet_ref: str | int) -> tuple[str, int]:
        return add_account(self.store, wallet_ref)

    def store_last_account(self, wallet_ref: str | int, account_number: int) -> None:
        store_last_account(self.store, wallet_ref, account_number)

    def remove_token(self, wallet_id: str, account_number: int, key: str) -> None:
        remove_token(self.store, wallet_id, account_number, key)
        self.daemon.refresh(self.path, wallet_id, account_number)

    def move_token_top(self, wallet_id: str, account_number: int, key: str) -> None:
        move_token_top(self.store, wallet_id, account_number, key)

    def open_monero(self, wallet_ref: str | int) -> MoneroView:
        """Monero accounts. Pauses HD-wallet sync for this wallet. Phrase stays in the core."""
        wallet = ensure_monero_accounts(self.store, wallet_ref)
        self.daemon.pause(self.path, wallet.id)
        core = MoneroCore.from_mnemonic(wallet.phrase)
        rows = []
        balances = self.monero_daemon.balances_for(wallet.id)
        scanned = self.monero_daemon.has_scan(wallet.id)
        for index in monero_account_indexes(wallet):
            account = core.account(index)
            title = (
                f"#{account.account} Primary account"
                if account.account == 0
                else f"#{account.account}"
            )
            if scanned:
                balance = balances.get(account.account, "0.000000000000")
            else:
                balance = PENDING
            rows.append(MoneroAccountRow(account.account, title, account.address, balance))
        log_service(f"monero accounts {wallet.name}, rows {len(rows)}")
        return MoneroView(
            wallet.id, wallet.name, rows,
            self.monero_daemon.history_for(wallet.id),
            self.monero_daemon.status,
        )

    def connect_monero(self, wallet_ref: str | int, *, replace: bool = False) -> str:
        """Start scan. "busy" if another wallet is scanning."""
        wallet = ensure_monero_accounts(self.store, wallet_ref)
        return self.monero_daemon.connect(wallet.id, replace=replace)

    def monero_status(self) -> MoneroSyncStatus:
        return self.monero_daemon.status

    def monero_settings(self, wallet_ref: str | int) -> tuple[str, str]:
        """Created date and restore height."""
        wallet = ensure_monero_accounts(self.store, wallet_ref)
        return monero_settings(self.store, wallet.id)

    def monero_mnemonics(self, wallet_ref: str | int) -> tuple[str, str]:
        """12 Cake words and 25 legacy words. Not logged."""
        wallet = get_wallet(self.store, wallet_ref)
        core = MoneroCore.from_mnemonic(wallet.phrase)
        log_service(f"monero mnemonics {wallet.name}")
        return core.mnemonic.phrase, core.to_legacy_mnemonic()

    def save_monero_settings(self, wallet_ref: str | int, created_raw: str, restore_raw: str) -> None:
        """Write date and restore height. Refuses while this wallet is scanning."""
        wallet = ensure_monero_accounts(self.store, wallet_ref)
        status = self.monero_daemon.status
        if status.running and status.wallet_id == wallet.id:
            raise WalletServiceError("stop the scan before changing the date or restore height")
        height = update_monero_settings(self.store, wallet.id, created_raw, restore_raw)
        if height is not None:
            self.monero_daemon.note_restore_height(wallet.id, height)

    async def stop_monero(self) -> None:
        """Stop the Monero scan."""
        await self.monero_daemon.stop()

    def add_monero_account(self, wallet_ref: str | int) -> MoneroView:
        """Add next Monero account and return the list."""
        add_monero_account(self.store, wallet_ref)
        return self.open_monero(wallet_ref)

    def open_monero_account(self, wallet_ref: str | int, account_index: int) -> MoneroAccountView:
        """Addresses of one Monero account. Includes subaddresses seen in the scan."""
        wallet = ensure_monero_accounts(self.store, wallet_ref)
        if account_index not in monero_account_indexes(wallet):
            raise WalletServiceError("this Monero account is not in the wallet")
        core = MoneroCore.from_mnemonic(wallet.phrase)
        outputs = self.monero_daemon.public_outputs(wallet.id)
        indexes = set(range(monero_address_count(wallet, account_index)))
        for item in outputs:
            if int(item.get("account") or 0) == account_index:
                indexes.add(int(item.get("subaddress") or 0))
        addresses = []
        labels = {}
        for index in sorted(indexes):
            item = core.subaddress(account_index, index)
            title = "#0 Primary address" if index == 0 else f"#{index}"
            addresses.append(MoneroAddressRow(index, title, item.address))
            labels[item.address] = title
        balances = self.monero_daemon.balances_for(wallet.id)
        if self.monero_daemon.has_scan(wallet.id):
            balance = balances.get(account_index, "0.000000000000")
        else:
            balance = PENDING
        primary = core.account(account_index)
        title = (
            "#0 Primary account"
            if primary.account == 0
            else f"#{primary.account} Account"
        )
        log_service(f"monero account {wallet.name} #{account_index}, addresses {len(addresses)}")
        return MoneroAccountView(
            wallet.id, account_index, title, primary.address, balance, addresses,
            monero_account_cards(outputs, account_index, labels),
        )

    def create_monero_address(self, wallet_ref: str | int, account_index: int) -> MoneroAccountView:
        """Create next subaddress and return the account view."""
        add_monero_address(self.store, wallet_ref, account_index)
        return self.open_monero_account(wallet_ref, account_index)

    def monero_explorer_url(self, address: str) -> str:
        """Explorer search URL. Empty address returns the explorer root."""
        if not address:
            return MONERO.explorer
        return f"{MONERO.explorer}/search?value={address}"

    def monero_recipient_error(self, text: str) -> str | None:
        """None if the address is valid, else form error text."""
        destination = (text or "").strip()
        if not destination:
            return "Enter the recipient address"
        try:
            valid = is_valid_address("xmr", destination)
        except Exception:
            valid = False
        if not valid:
            return "Invalid address format"
        return None

    def monero_amount_atomic(self, text: str) -> int:
        """Amount in atomic units. 1 XMR = 10^12."""
        raw = (text or "").strip().replace(",", ".")
        if not raw:
            raise WalletServiceError("Enter the amount")
        if not plain_amount(raw):
            raise WalletServiceError("Invalid amount")
        value = Decimal(raw)
        if value <= 0:
            raise WalletServiceError("Invalid amount")
        atomic = value * Decimal(10**12)
        if atomic != atomic.to_integral_value():
            raise WalletServiceError("Amount has too many decimal places")
        return int(atomic)

    def monero_unlocked(self, wallet_ref: str | int, account_index: int) -> str:
        """Unlocked amount. Empty without a scan."""
        wallet = ensure_monero_accounts(self.store, wallet_ref)
        if not self.monero_daemon.has_scan(wallet.id):
            return ""
        return self.monero_daemon.unlocked_for(wallet.id).get(account_index, "0.000000000000")

    def monero_send_ready(self, wallet_ref: str | int) -> bool:
        """True after Connect and full sync."""
        wallet = ensure_monero_accounts(self.store, wallet_ref)
        return self.monero_daemon.send_ready(wallet.id)

    async def preview_monero(self, wallet_ref: str | int, account_index: int, to: str, amount_text: str) -> str:
        """Build transfer and return preview text. Does not broadcast."""
        problem = self.monero_recipient_error(to)
        if problem:
            raise WalletServiceError(problem)
        amount = None if not (amount_text or "").strip() else self.monero_amount_atomic(amount_text)
        wallet = ensure_monero_accounts(self.store, wallet_ref)
        if not self.monero_daemon.send_ready(wallet.id):
            raise WalletServiceError("Please connect and wait for synchronization")
        return await self.monero_daemon.preview_transfer(wallet.id, account_index, to.strip(), amount)

    def monero_unresolved(self, wallet_ref: str | int, account_index: int) -> str:
        """Text while this account's send outcome is unknown. Empty if clear."""
        wallet = ensure_monero_accounts(self.store, wallet_ref)
        return self.monero_daemon.unresolved_text(wallet.id, account_index)

    def monero_draft_ready(self, wallet_ref: str | int, account_index: int) -> bool:
        """True if this account has a built transfer in memory."""
        wallet = ensure_monero_accounts(self.store, wallet_ref)
        return self.monero_daemon.draft_ready(wallet.id, account_index)

    async def send_monero(self, wallet_ref: str | int, account_index: int, to: str, amount_text: str) -> str:
        """Send XMR. Empty address and amount confirm the existing draft. Empty amount with address confirms a sweep."""
        wallet = ensure_monero_accounts(self.store, wallet_ref)
        if not self.monero_daemon.send_ready(wallet.id):
            raise WalletServiceError("Please connect and wait for synchronization")
        if not (to or "").strip() and not (amount_text or "").strip():
            return await self.monero_daemon.send_transfer(wallet.id, account_index, "", None)
        problem = self.monero_recipient_error(to)
        if problem:
            raise WalletServiceError(problem)
        amount = None if not (amount_text or "").strip() else self.monero_amount_atomic(amount_text)
        return await self.monero_daemon.send_transfer(wallet.id, account_index, to.strip(), amount)

    def request_monero_chart(self, days: int = 7) -> None:
        """Request XMR chart."""
        self.daemon.ensure_chart("XMR", days)

    def monero_chart(self, days: int = 7) -> tuple[ChartView | None, str | None, str | None]:
        """Chart, last price, period change. Empty until points exist."""
        chart = self.ctx.portfolio.chart_view("XMR", days)
        price, change = _chart_market(chart)
        return chart, price, change

    async def xmr_usd(self) -> str:
        """XMR USD price from CoinGecko."""
        try:
            prices = await usd_prices(
                ["XMR"], ids={"XMR": "monero"}, client=self.ctx.clients.http,
            )
        except Exception as err:
            log_error(f"xmr price failed {type(err).__name__}")
            return "n/a"
        value = prices.get("XMR")
        if value is None:
            return PENDING
        return format_usd_total(Decimal(value))

    def open_account(self, wallet_ref: str | int, account_number: int) -> AccountView:
        """Account rows and known amounts. Phrase is not returned."""
        wallet = get_wallet(self.store, wallet_ref)
        if account_number > wallet.accounts:
            account_number = 1
        record = wallet.record(account_number)
        rows = apply_order(
            holdings_for(wallet.phrase, account_number - 1, record.tokens),
            record.order,
        )
        remember_account(self.ctx.portfolio, wallet.name, wallet.id, account_number, rows)
        apply_saved(self.ctx.portfolio, wallet, account_number, rows)
        self._seed_history(wallet, account_number, rows)
        amounts = self.amounts_for(rows)
        self.daemon.watch(self.path, wallet.id, account_number)
        total = self.account_total(wallet.id, account_number)
        return AccountView(
            wallet.id, wallet.name, wallet.accounts, account_number, rows, amounts, total,
        )

    def amounts_for(self, rows: list[Holding]) -> dict[str, tuple[str, str]]:
        return {row.key: cell_columns(self.ctx.portfolio, row) for row in rows}

    def account_total(self, wallet_ref: str | int, account_number: int) -> str:
        """Account USD total from memory, else file cache. Does not start sync."""
        wallet = get_wallet(self.store, wallet_ref)
        if account_number > wallet.accounts:
            account_number = 1
        live = self.ctx.portfolio.account_total(wallet.id, account_number)
        if live is not None and live != "...":
            return live
        return total_from_record(wallet.record(account_number))

    def account_totals(self, wallet_ref: str | int) -> list[tuple[int, str]]:
        """Account number and total. No network."""
        wallet = get_wallet(self.store, wallet_ref)
        return [
            (number, self.account_total(wallet.id, number))
            for number in range(1, wallet.accounts + 1)
        ]

    def btc_receive_address(self, row: Holding) -> str | None:
        scan = self.ctx.portfolio.btc_scan(row.symbol, row.address)
        if scan is None:
            return None
        return scan.receive_address

    def account_count(self, wallet_ref: str | int) -> int:
        return get_wallet(self.store, wallet_ref).accounts

    def send_form(self, row: Holding) -> SendForm:
        return handler_for(row).form(row)

    def recipient_error(self, row: Holding, text: str) -> str | None:
        """None if valid, else form error text."""
        destination = (text or "").strip()
        if not destination:
            return "Enter the recipient address"
        try:
            valid = is_valid_address(row.network, destination)
        except Exception:
            valid = False
        if not valid:
            return "Invalid address format"
        return None

    def available_amount(self, row: Holding) -> str:
        asset = self.ctx.portfolio.touch(row)
        amount = asset.native
        if not amount:
            _, _, amount = shown_amounts(asset.text)
        if not amount or amount in ("...", "network error"):
            return "…"
        return amount

    def open_asset(self, row: Holding, days: int = 7) -> None:
        """Request chart for this coin."""
        self.daemon.ensure_chart(_chart_name(row), days)

    def asset_view(self, wallet_id: str, account_number: int, row: Holding,
                   fallback: str | None = None, days: int = 7) -> AssetView:
        """Amounts and history from memory. Phrase is not returned."""
        asset = self.ctx.portfolio.find(*self.ctx.portfolio.row_id(row))
        text = fallback
        if asset is not None and asset.text:
            text = asset.text
        elif asset is not None and asset.error:
            text = asset.error
        usd, native, bare = shown_amounts(text)
        scan = self.ctx.portfolio.btc_scan(row.symbol, row.address)
        address = scan.receive_address if scan is not None else row.address
        synced = asset.synced if asset is not None else None
        branches = format_branches(scan) if scan is not None else None
        history = self._history_text(wallet_id, account_number, row)
        copy_amount = asset.native if asset is not None and asset.native else bare
        chart = self.ctx.portfolio.chart_view(_chart_name(row), days)
        price, change = _chart_market(chart)
        return AssetView(
            usd, native, address, synced, branches, history, copy_amount,
            self._history_cards(wallet_id, account_number, row),
            chart, price, change,
            branch_cards(scan) if scan is not None else [],
        )

    def public_address(self, row: Holding) -> str:
        scan = self.ctx.portfolio.btc_scan(row.symbol, row.address)
        if scan is not None:
            return scan.receive_address
        return row.address

    def explorer_url(self, row: Holding) -> str:
        """Explorer URL. Empty if the network is unknown."""
        address = self.public_address(row)
        network = (row.network or "").lower()
        if network in ("ethereum", "eth"):
            return f"{ETHEREUM.explorer}/address/{address}"
        if network in ("bsc", "bnb"):
            return f"{BSC.explorer}/address/{address}"
        if network in ("bitcoin", "btc"):
            return f"{BITCOIN.explorer}/address/{address}"
        if network in ("tron", "trx"):
            return f"{TRON.explorer}/#/address/{address}"
        return ""

    def start(self) -> None:
        self.daemon.start()
        self.net_watch.start()

    async def stop(self) -> None:
        await self.monero_daemon.stop()
        await self.daemon.stop()
        await self.net_watch.stop()
        await self.ctx.aclose()

    def _seed_history(self, wallet: Wallet, account_number: int, rows: list[Holding]) -> None:
        record = wallet.record(account_number)
        stamps = {
            "btc": record.btc_synced,
            "eth": record.eth_synced,
            "usdt": record.usdt_synced,
            "trx": record.trx_synced,
            "usdt-trx": record.usdt_trx_synced,
        }
        for token in record.tokens:
            address = str(token.get("address") or "")
            if token.get("synced") and address:
                if str(token.get("network") or "") == "tron":
                    stamps["trc20:" + address] = token["synced"]
                else:
                    stamps["erc20:" + address.lower()] = token["synced"]
        for row in rows:
            saved = record.transactions.get(row.key) or []
            if not isinstance(saved, list):
                saved = []
            self.ctx.portfolio.seed_history(
                wallet.id, account_number, row.key, saved, stamps.get(row.key),
            )

    def _history_text(self, wallet_id: str, account_number: int, row: Holding) -> str:
        try:
            wallet = get_wallet(self.store, wallet_id)
        except (WalletFileError, WalletServiceError) as err:
            log_error(f"api history: wallet could not be read, {type(err).__name__}")
            return "Transactions\nnetwork error"
        view = self.ctx.portfolio.history_view(wallet.id, account_number, row.key)
        if view is None:
            return "Transactions\nnothing"
        if view.error and not view.items:
            return "Transactions\nnetwork error"
        try:
            handler = handler_for(row)
            scan = self.ctx.portfolio.btc_scan(row.symbol, row.address)
            book = handler.address_book(wallet.phrase, wallet.accounts, scan)
        except Exception as err:
            log_error(f"api address labels failed, {type(err).__name__}")
            book = {}
        return render_history(
            row.key, view.items, book, view.synced,
            ticker=row.symbol, decimals=row.decimals,
        )

    def _history_cards(self, wallet_id: str, account_number: int, row: Holding) -> list[dict]:
        try:
            wallet = get_wallet(self.store, wallet_id)
        except (WalletFileError, WalletServiceError):
            return []
        view = self.ctx.portfolio.history_view(wallet.id, account_number, row.key)
        if view is None or not view.items:
            return []
        try:
            handler = handler_for(row)
            scan = self.ctx.portfolio.btc_scan(row.symbol, row.address)
            book = handler.address_book(wallet.phrase, wallet.accounts, scan)
        except Exception as err:
            log_error(f"api address labels failed, {type(err).__name__}")
            book = {}
        return history_cards(
            row.key, view.items, book, ticker=row.symbol, decimals=row.decimals,
            account=account_number,
        )


def _chart_name(row: Holding) -> str:
    """Chart key: ticker, or token key for added tokens."""
    return row.key if row.key.startswith(("erc20:", "trc20:")) else row.symbol


def _chart_market(chart: ChartView | None) -> tuple[str | None, str | None]:
    """Last price and period change."""
    if chart is None or len(chart.points) < 1:
        return None, None
    try:
        last = float(chart.points[-1][1])
        first = float(chart.points[0][1])
    except (TypeError, ValueError):
        return None, None
    price = f"{last:,.2f} $".replace(",", " ")
    if first == 0:
        return price, None
    delta = (last - first) / first * 100
    sign = "+" if delta >= 0 else ""
    return price, f"{sign}{delta:.2f}%"


__all__ = [
    "AccountView",
    "AssetView",
    "WalletCard",
    "WalletCore",
    "WalletFileError",
    "WalletServiceError",
]
