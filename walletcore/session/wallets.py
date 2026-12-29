"""Wallet file operations. Synchronous. Phrase and private key are not logged."""

from __future__ import annotations

import base64

from pychainlib import CryptoCore, InvalidMnemonicError
from pychainlib.chain import MoneroScan
from pychainlib.chain import ETHEREUM

from ..storage.format import (
    AccountRecord,
    CreatedDateError,
    Wallet,
    WalletFileError,
    parse_created,
    today_created,
    validate_name,
)
from ..runtime.journal import log_error, log_service
from .store import WalletStore


#: Wallet id (str) or list position (int).
WalletRef = str | int


class WalletServiceError(Exception):
    """User-facing error. No secret in the text."""


def load_wallets(store: WalletStore) -> list[Wallet]:
    """Read wallets. Missing file is an empty list. Legacy text is rewritten to JSON."""
    log_service(f"wallets.load_wallets() reading {store.path.name}")
    legacy = store.is_legacy()
    wallets = store.load()
    dated = _fill_missing_created(wallets) if store.opened else False
    if legacy or dated or store.take_rewrite():
        store.save(wallets)
        log_service(f"wallets.load_wallets() file rewritten to current json, wallets {len(wallets)}")
    names = ", ".join(wallet.name for wallet in wallets) or "empty"
    log_service(f"wallets.load_wallets() done, wallets {len(wallets)}: {names}")
    return wallets


def create_wallet(store: WalletStore, name: str, words_raw: str) -> tuple[str, str]:
    """New phrase. Returns (phrase, wallet id). Phrase is not logged."""
    name = name.strip()
    words = _word_count(words_raw)
    if words != 12:
        raise WalletServiceError("need 12 words")
    log_service(f"wallets.create_wallet() name={name!r} words={words}")
    wallets = _load_or_raise(store)
    _require_name(name, wallets)
    core = CryptoCore.generate(words=words)
    wallet = Wallet(name, core.mnemonic.phrase, 1, created=today_created())
    wallets.append(wallet)
    store.save(wallets)
    log_service(f"wallets.create_wallet() wrote {name}, accounts 1, id {wallet.id}")
    return core.mnemonic.phrase, wallet.id


def import_wallet(store: WalletStore, name: str, phrase_raw: str, created_raw: str = "") -> str:
    """Import a phrase. Returns wallet id. Created date is required."""
    name = name.strip()
    phrase_raw = phrase_raw.strip()
    log_service(f"wallets.import_wallet() name={name!r}, phrase is not logged")
    if not phrase_raw:
        raise WalletServiceError("mnemonic words are required")
    if len(phrase_raw.split()) != 12:
        raise WalletServiceError("the phrase must be 12 words")
    if not created_raw.strip():
        raise WalletServiceError("created date is required")
    try:
        created = parse_created(created_raw)
    except CreatedDateError as err:
        raise WalletServiceError(str(err)) from err
    wallets = _load_or_raise(store)
    _require_name(name, wallets)
    try:
        core = CryptoCore.from_mnemonic(phrase_raw)
    except InvalidMnemonicError as err:
        log_error(f"wallets.import_wallet() refused, {type(err).__name__}")
        raise WalletServiceError(f"the phrase did not match: {err}") from err
    wallet = Wallet(name, core.mnemonic.phrase, 1, created=created)
    wallets.append(wallet)
    store.save(wallets)
    log_service(f"wallets.import_wallet() wrote {name}, id {wallet.id}")
    return wallet.id


def rename_wallet(store: WalletStore, ref: WalletRef, name: str) -> None:
    """Rename. Phrase and accounts stay."""
    name = name.strip()
    log_service(f"wallets.rename_wallet() wallet={ref} new_name={name!r}")
    wallets = _load_or_raise(store)
    wallet = _find(wallets, ref)
    others = [item for item in wallets if item is not wallet]
    _require_name(name, others)
    previous = wallet.name
    wallet.name = name
    store.save(wallets)
    log_service(f"wallets.rename_wallet() {previous} → {name}")


def delete_wallet(store: WalletStore, ref: WalletRef) -> str:
    """Remove the wallet from the file. Returns the deleted id. File itself stays."""
    log_service(f"wallets.delete_wallet() wallet={ref}")
    wallets = _load_or_raise(store)
    wallet = _find(wallets, ref)
    wallets.remove(wallet)
    store.save(wallets)
    log_service(f"wallets.delete_wallet() deleted {wallet.name}, id {wallet.id}, left {len(wallets)}")
    return wallet.id


def add_account(store: WalletStore, ref: WalletRef) -> tuple[str, int]:
    """Add one account. Returns (name, new count)."""
    log_service(f"wallets.add_account() wallet={ref}")
    wallets = _load_or_raise(store)
    wallet = _find(wallets, ref)
    wallet.accounts += 1
    wallet.details.append(AccountRecord())
    wallet.last_account = wallet.accounts
    store.save(wallets)
    log_service(f"wallets.add_account() {wallet.name} now accounts {wallet.accounts}")
    return wallet.name, wallet.accounts


def store_last_account(store: WalletStore, ref: WalletRef, account_number: int) -> None:
    """Remember last viewed account."""
    log_service(f"wallets.store_last_account() wallet={ref} account={account_number}")
    wallets = _load_or_raise(store)
    wallet = _find(wallets, ref)
    if not 1 <= account_number <= wallet.accounts:
        raise WalletServiceError(f"no account {account_number}")
    if wallet.last_account == account_number:
        return
    wallet.last_account = account_number
    store.save(wallets)
    log_service(f"wallets.store_last_account() {wallet.name} now starts at account {account_number}")


def store_balance(
    store: WalletStore, ref: WalletRef, account_number: int, symbol: str, usd: str, amount: str,
    synced: str | None = None,
) -> None:
    """Store last successful balance. usd and amount are strings without $ or ticker. synced is "DD.MM.YYYY HH:MM"."""
    wallets = _load_or_raise(store)
    wallet = _find(wallets, ref)
    record = wallet.record(account_number)
    stored = {"usd": usd, "amount_base": amount}
    if synced:
        stored["synced"] = synced
    record.balances[symbol] = stored
    store.save(wallets)
    log_service(
        f"wallets.store_balance() {wallet.name} account {account_number} {symbol}"
    )


def store_transactions(
    store: WalletStore, ref: WalletRef, account_number: int, symbol: str, items: list,
    synced: str | None = None,
) -> None:
    """Store last successful transaction list. Updates btc/eth/trx block from item heights."""
    wallets = _load_or_raise(store)
    wallet = _find(wallets, ref)
    record = wallet.record(account_number)
    record.transactions[symbol] = items
    heights = [item.get("block") for item in items if isinstance(item.get("block"), int)]
    if heights and symbol == "btc":
        record.btc_block = max(heights)
    if heights and symbol == "eth":
        record.eth_block = max(heights)
    if heights and symbol == "trx":
        record.trx_block = max(heights)
    if synced and symbol == "btc":
        record.btc_synced = synced
    if synced and symbol == "eth":
        record.eth_synced = synced
    if synced and symbol == "usdt":
        record.usdt_synced = synced
    if synced and symbol == "trx":
        record.trx_synced = synced
    if synced and symbol == "usdt-trx":
        record.usdt_trx_synced = synced
    if synced and (symbol.startswith("erc20:") or symbol.startswith("trc20:")):
        for token in record.tokens:
            if _token_key(token) == symbol:
                token["synced"] = synced
    store.save(wallets)
    log_service(
        f"wallets.store_transactions() {wallet.name} account {account_number} "
        f"{symbol} {len(items)}"
    )


#: First Monero open creates three accounts, matching Monero GUI.
MONERO_DEFAULT_ACCOUNTS = 3


def ensure_monero_accounts(store: WalletStore, ref: WalletRef) -> Wallet:
    """On first open write account0..2. Existing accounts are left as-is."""
    wallets = _load_or_raise(store)
    wallet = _find(wallets, ref)
    from ..storage.format import monero_account_indexes

    if monero_account_indexes(wallet):
        return wallet
    accounts = {f"account{index}": {} for index in range(MONERO_DEFAULT_ACCOUNTS)}
    monero = dict(wallet.monero)
    monero["accounts"] = accounts
    wallet.monero = monero
    store.save(wallets)
    log_service(f"wallets.ensure_monero_accounts() {wallet.name}, accounts {MONERO_DEFAULT_ACCOUNTS}")
    return wallet


def add_monero_account(store: WalletStore, ref: WalletRef) -> int:
    """Add next Monero account. Returns 0-based index."""
    wallet = ensure_monero_accounts(store, ref)
    wallets = _load_or_raise(store)
    wallet = _find(wallets, ref)
    from ..storage.format import monero_account_indexes

    indexes = monero_account_indexes(wallet)
    nxt = (indexes[-1] + 1) if indexes else 0
    accounts = dict(wallet.monero.get("accounts") or {})
    accounts[f"account{nxt}"] = {}
    monero = dict(wallet.monero)
    monero["accounts"] = accounts
    wallet.monero = monero
    store.save(wallets)
    log_service(f"wallets.add_monero_account() {wallet.name}, account {nxt}")
    return nxt


def add_monero_address(store: WalletStore, ref: WalletRef, account: int) -> int:
    """Next subaddress. Returns its index."""
    wallet = ensure_monero_accounts(store, ref)
    wallets = _load_or_raise(store)
    wallet = _find(wallets, ref)
    from ..storage.format import monero_account_indexes, monero_address_count

    if account not in monero_account_indexes(wallet):
        raise WalletServiceError("this Monero account is not in the wallet")
    accounts = dict(wallet.monero.get("accounts") or {})
    body = dict(accounts.get(f"account{account}") or {})
    nxt = monero_address_count(wallet, account)
    body["addresses"] = nxt + 1
    accounts[f"account{account}"] = body
    monero = dict(wallet.monero)
    monero["accounts"] = accounts
    wallet.monero = monero
    store.save(wallets)
    log_service(f"wallets.add_monero_address() {wallet.name}, account {account}, address {nxt}")
    return nxt


#: Fallback created date for records that have none. Monero scan needs a start.
MISSING_CREATED = "10.12.2026"


def _fill_missing_created(wallets: list[Wallet]) -> bool:
    """Fill empty created dates. True if the file must be rewritten."""
    changed = False
    for wallet in wallets:
        if not wallet.created:
            wallet.created = MISSING_CREATED
            changed = True
    return changed


def store_monero_scan(store: WalletStore, ref: WalletRef, scan_b64: str, height: int,
                      restore_height: int | None = None) -> None:
    """Save scan snapshot. Contains output secrets; stored only in wallet.dat."""
    wallets = _load_or_raise(store)
    wallet = _find(wallets, ref)
    monero = dict(wallet.monero)
    monero["scan"] = scan_b64
    monero["scan_height"] = height
    if isinstance(restore_height, int) and not isinstance(restore_height, bool) and restore_height >= 0:
        monero["restore_height"] = restore_height
        monero.pop("restore_from_date", None)
    wallet.monero = monero
    store.save(wallets)
    log_service(f"wallets.store_monero_scan() {wallet.name}, height {height}")


def monero_settings(store: WalletStore, ref: WalletRef) -> tuple[str, str]:
    """Created date and restore height. No secrets."""
    wallet = get_wallet(store, ref)
    created = wallet.created or ""
    height = _restore_height_value(wallet)
    return created, "" if height is None else str(height)


def update_monero_settings(store: WalletStore, ref: WalletRef, created_raw: str, restore_raw: str) -> int | None:
    """Write created date and restore height. Empty height means compute from the date."""
    created_raw = created_raw.strip()
    if not created_raw:
        raise WalletServiceError("created date is required")
    try:
        created = parse_created(created_raw)
    except CreatedDateError as err:
        raise WalletServiceError(str(err)) from err
    if created is None:
        raise WalletServiceError("created date is required")
    text = restore_raw.strip()
    if text and not text.isdigit():
        raise WalletServiceError("restore height must be a block number")
    wallets = _load_or_raise(store)
    wallet = _find(wallets, ref)
    wallet.created = created
    monero = dict(wallet.monero)
    if not text:
        monero.pop("restore_height", None)
        monero["restore_from_date"] = True
        wallet.monero = monero
        store.save(wallets)
        log_service(f"wallets.update_monero_settings() {wallet.name}, restore_height from date")
        return None
    height = int(text)
    monero["restore_height"] = height
    monero.pop("restore_from_date", None)
    # Snapshot height is left as-is; Connect compares restore_height separately.
    wallet.monero = monero
    store.save(wallets)
    log_service(f"wallets.update_monero_settings() {wallet.name}, restore_height={height}")
    return height


def _restore_height_value(wallet) -> int | None:
    if wallet.monero.get("restore_from_date") is True:
        return None
    height = wallet.monero.get("restore_height")
    if isinstance(height, int) and not isinstance(height, bool) and height >= 0:
        return height
    raw = wallet.monero.get("scan")
    if not isinstance(raw, str) or not raw:
        return None
    try:
        return MoneroScan.from_bytes(base64.b64decode(raw)).restore_height
    except Exception:
        return None


def get_wallet(store: WalletStore, ref: WalletRef) -> Wallet:
    """Wallet by id or file position."""
    wallets = _load_or_raise(store)
    wallet = _find(wallets, ref)
    log_service(f"wallets.get_wallet() {wallet.name}, accounts {wallet.accounts}")
    return wallet


def _find(wallets: list[Wallet], ref: WalletRef) -> Wallet:
    """str is wallet id, int is file position."""
    if isinstance(ref, str):
        for wallet in wallets:
            if wallet.id == ref:
                return wallet
    elif isinstance(ref, int) and 0 <= ref < len(wallets):
        return wallets[ref]
    raise WalletServiceError("no such wallet")


def _load_or_raise(store: WalletStore) -> list[Wallet]:
    try:
        return store.load()
    except WalletFileError:
        log_error(f"wallets file {store.path.name} cannot be read")
        raise


def _require_name(name: str, wallets: list[Wallet]) -> None:
    reason = validate_name(name, wallets)
    if reason:
        log_error(f"wallets name rejected: {reason}")
        raise WalletServiceError(reason)


def _token_key(token: dict) -> str:
    """Row key. TRON addresses are not lowercased."""
    address = str(token.get("address") or "")
    if str(token.get("network") or "") == "tron":
        return "trc20:" + address
    return "erc20:" + address.lower()


def add_token(
    store: WalletStore, ref: WalletRef, account_number: int, symbol: str, address: str, decimals: int,
    network: str = "ethereum",
) -> None:
    """Add a token. Duplicate contract and built-in USDT are rejected."""
    from pychainlib.chain import TRON

    wallets = _load_or_raise(store)
    wallet = _find(wallets, ref)
    record = wallet.record(account_number)
    net = network.strip().lower()
    if net in ("tron", "trx"):
        if address == TRON.token("USDT").address:
            raise WalletServiceError("USDT on TRON is already in the list")
        for token in record.tokens:
            if str(token.get("network")) == "tron" and token.get("address") == address:
                raise WalletServiceError("this token is already in the list")
        record.tokens.append({
            "symbol": symbol, "address": address, "decimals": decimals, "network": "tron",
        })
    else:
        if address.lower() == ETHEREUM.token("USDT").address.lower():
            raise WalletServiceError("USDT is already in the list")
        for token in record.tokens:
            if str(token.get("network") or "ethereum") != "tron" and str(token.get("address", "")).lower() == address.lower():
                raise WalletServiceError("this token is already in the list")
        record.tokens.append({"symbol": symbol, "address": address, "decimals": decimals})
    store.save(wallets)
    log_service(
        f"wallets.add_token() {wallet.name} account {account_number} {symbol} {address}"
    )


def remove_token(store: WalletStore, ref: WalletRef, account_number: int, key: str) -> None:
    """Remove an added token. Built-in rows cannot be hidden."""
    wallets = _load_or_raise(store)
    wallet = _find(wallets, ref)
    record = wallet.record(account_number)
    kept = [
        token for token in record.tokens
        if _token_key(token) != key
    ]
    if len(kept) == len(record.tokens):
        raise WalletServiceError("this row cannot be hidden")
    record.tokens = kept
    record.balances.pop(key, None)
    record.transactions.pop(key, None)
    record.order = [item for item in record.order if item != key]
    store.save(wallets)
    log_service(f"wallets.remove_token() {wallet.name} account {account_number} {key}")


def move_token_top(store: WalletStore, ref: WalletRef, account_number: int, key: str) -> None:
    """Move the row to the top."""
    from ..account.balances import apply_order, holdings_for

    wallets = _load_or_raise(store)
    wallet = _find(wallets, ref)
    record = wallet.record(account_number)
    rows = apply_order(holdings_for(wallet.phrase, account_number - 1, record.tokens), record.order)
    keys = [row.key for row in rows]
    if key not in keys:
        raise WalletServiceError("this row is not in the list")
    record.order = [key] + [item for item in keys if item != key]
    store.save(wallets)
    log_service(f"wallets.move_token_top() {wallet.name} account {account_number} {key}")


def _word_count(raw: str) -> int:
    """12 words only. Empty field means 12."""
    raw = raw.strip()
    if raw in ("", "12"):
        return 12
    raise WalletServiceError("need 12 words")
