"""wallet.dat JSON Lines. First line: {"wallet_internal": null}. Then one wallet per line.

Legacy "name phrase count" is still read; those wallets get created date 01.11.2026.
"""

from __future__ import annotations

import json
import os
import re
import secrets
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from pychainlib import is_valid_address

# BIP-39 phrase lengths.
_PHRASE_LENGTHS = (12, 15, 18, 21, 24)

# DD.MM.YYYY only.
_DATE = re.compile(r"\d{2}\.\d{2}\.\d{4}")

# Created date for wallets that predate JSON.
LEGACY_CREATED = "01.11.2026"

_INTERNAL_KEY = "wallet_internal"


class WalletFileError(Exception):
    """Wallet file cannot be read. Error text does not contain the phrase."""


class CreatedDateError(Exception):
    """The date is not DD.MM.YYYY, or that date does not exist."""


@dataclass
class AccountRecord:
    """One account. Balances are strings without $ or ticker; amount_base is display units, not satoshi/wei."""

    balances: dict[str, dict] = field(default_factory=dict)
    # symbol → transaction list. Old empty list reads as {}.
    transactions: dict = field(default_factory=dict)
    btc_block: int | None = None
    eth_block: int | None = None
    trx_block: int | None = None
    # Last successful history, "DD.MM.YYYY HH:MM".
    btc_synced: str | None = None
    eth_synced: str | None = None
    usdt_synced: str | None = None
    trx_synced: str | None = None
    usdt_trx_synced: str | None = None
    # Added tokens. Built-in USDT is not stored here.
    tokens: list[dict] = field(default_factory=list)
    # Screen row order. Empty means default order.
    order: list[str] = field(default_factory=list)


def new_wallet_id() -> str:
    """12 random hex chars."""
    return secrets.token_hex(6)


@dataclass
class Wallet:
    """One wallet. Phrase is hidden in repr. id is the stable key."""

    name: str
    phrase: str
    accounts: int = 1
    created: str | None = None
    # 1-based last viewed account. Missing means 1.
    last_account: int = 1
    details: list[AccountRecord] = field(default_factory=list)
    id: str = field(default_factory=new_wallet_id)
    # Monero data. Empty dict is not written until first Monero open.
    monero: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.details:
            self.accounts = len(self.details)
        else:
            self.details = [AccountRecord() for _ in range(self.accounts)]
        if (
            isinstance(self.last_account, bool)
            or not isinstance(self.last_account, int)
            or not 1 <= self.last_account <= self.accounts
        ):
            self.last_account = 1

    def __repr__(self) -> str:
        return (
            f"Wallet(id={self.id!r}, name={self.name!r}, accounts={self.accounts}, "
            f"last_account={self.last_account}, created={self.created!r})"
        )

    def record(self, account_number: int) -> AccountRecord:
        """account_number is 1-based."""
        index = account_number - 1
        if not 0 <= index < len(self.details):
            raise WalletFileError(f"no account {account_number}")
        return self.details[index]


def parse_created(raw: str) -> str | None:
    """Empty string means no date. Otherwise DD.MM.YYYY."""
    text = raw.strip()
    if not text:
        return None
    if _DATE.fullmatch(text) is None:
        raise CreatedDateError("date must be DD.MM.YYYY, for example 01.11.2026")
    day, month, year = (int(part) for part in text.split("."))
    try:
        date(year, month, day)
    except ValueError:
        raise CreatedDateError("no such date") from None
    return text


def today_created() -> str:
    """Today as DD.MM.YYYY."""
    return date.today().strftime("%d.%m.%Y")


def write_bytes(path: Path, data: bytes) -> None:
    """Atomic replace. OSError becomes WalletFileError; the old file stays."""
    try:
        _replace_file(path, data)
    except OSError as err:
        raise WalletFileError(f"the wallet file cannot be written: {err.strerror or type(err).__name__}") from None


def _replace_file(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if os.name != "nt":
            os.chmod(temporary, 0o600)
        os.replace(temporary, path)
        if os.name != "nt":
            os.chmod(path, 0o600)
    finally:
        if temporary.exists():
            temporary.unlink()


def serialize(wallets: list[Wallet], internals: dict | None = None) -> str:
    """Service line plus one line per wallet."""
    internal = dict(internals or {_INTERNAL_KEY: None})
    if _INTERNAL_KEY not in internal:
        internal = {_INTERNAL_KEY: None, **internal}
    lines = [_dump(internal)]
    lines.extend(_dump(_wallet_to_json(wallet)) for wallet in wallets)
    return "\n".join(lines) + "\n"


def parse_text(text: str) -> tuple[list[Wallet], dict, bool]:
    """Parse file text. Third value: rewrite needed."""
    content = [
        (number, raw.strip())
        for number, raw in enumerate(text.splitlines(), start=1)
        if raw.strip() and not raw.strip().startswith("#")
    ]
    if not content:
        return [], {_INTERNAL_KEY: None}, False
    if content[0][1].startswith("{"):
        return _load_jsonl(content)
    return _load_legacy(content), {_INTERNAL_KEY: None}, True


def is_legacy_text(text: str) -> bool:
    """Text is still the old "name phrase count" form, not JSON."""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        return not line.startswith("{")
    return False


def validate_name(name: str, wallets: list[Wallet]) -> str | None:
    """None if the name is fine, else a short reason."""
    if not name:
        return "the name cannot be empty"
    if any(char.isspace() for char in name) or name.startswith("#"):
        return "the name is one word, with no spaces and no #"
    if any(wallet.name == name for wallet in wallets):
        return f"wallet {name} already exists"
    return None


def _dump(obj: dict) -> str:
    return json.dumps(obj, ensure_ascii=False)


def _load_jsonl(content: list[tuple[int, str]]) -> tuple[list[Wallet], dict, bool]:
    first_no, first = content[0]
    internal = _object(first_no, first)
    if _INTERNAL_KEY not in internal:
        raise WalletFileError(f"line {first_no}: the first line must be the service line")
    wallets: list[Wallet] = []
    seen: set[str] = set()
    upgraded = False
    ids: set[str] = set()
    for line_no, line in content[1:]:
        wallet, changed = _wallet_from_json(line_no, _object(line_no, line))
        if wallet.id in ids:
            wallet.id = new_wallet_id()
            changed = True
        ids.add(wallet.id)
        upgraded = upgraded or changed
        if wallet.name in seen:
            raise WalletFileError(f"line {line_no}: name {wallet.name} is already in the file")
        seen.add(wallet.name)
        wallets.append(wallet)
    return wallets, internal, upgraded


def _load_legacy(content: list[tuple[int, str]]) -> list[Wallet]:
    wallets: list[Wallet] = []
    seen: set[str] = set()
    for line_no, line in content:
        wallet = _parse_legacy(line_no, line)
        if wallet.name in seen:
            raise WalletFileError(f"line {line_no}: name {wallet.name} is already in the file")
        seen.add(wallet.name)
        wallets.append(wallet)
    return wallets


def _object(line_no: int, line: str) -> dict:
    try:
        obj = json.loads(line)
    except json.JSONDecodeError:
        raise WalletFileError(f"line {line_no}: this is not json") from None
    if not isinstance(obj, dict):
        raise WalletFileError(f"line {line_no}: expected a json object")
    return obj


def _wallet_from_json(line_no: int, obj: dict) -> tuple[Wallet, bool]:
    name = obj.get("name")
    mnemonic = obj.get("mnemonic")
    if not isinstance(name, str) or validate_name(name, []) is not None:
        raise WalletFileError(f"line {line_no}: the wallet name is written incorrectly")
    if not isinstance(mnemonic, str):
        raise WalletFileError(f"line {line_no}: no mnemonic")
    words = mnemonic.split()
    if len(words) not in _PHRASE_LENGTHS:
        raise WalletFileError(
            f"line {line_no}: the phrase has {len(words)} words, expected 12, 15, 18, 21 or 24"
        )
    created = obj.get("created")
    if created is not None:
        if not isinstance(created, str):
            raise WalletFileError(f"line {line_no}: the created date is written incorrectly")
        try:
            created = parse_created(created)
        except CreatedDateError as err:
            raise WalletFileError(f"line {line_no}: {err}") from None
    raw_accounts = obj.get("accounts")
    if not isinstance(raw_accounts, list) or not raw_accounts:
        raise WalletFileError(f"line {line_no}: an account list is required")
    changed = False
    details = []
    for item in raw_accounts:
        record, account_changed = _account_from_json(line_no, item)
        details.append(record)
        changed = changed or account_changed
    wallet_id = obj.get("id")
    if not isinstance(wallet_id, str) or not re.fullmatch(r"[0-9a-f]{12}", wallet_id):
        # Pre-id file: assign a new id and rewrite.
        wallet_id = new_wallet_id()
        changed = True
    last_account, last_changed = _last_account(obj, len(details))
    changed = changed or last_changed
    monero, monero_changed = _monero_from_json(obj.get("monero"))
    changed = changed or monero_changed
    return Wallet(
        name, " ".join(words), created=created, last_account=last_account,
        details=details, id=wallet_id, monero=monero,
    ), changed


def _last_account(obj: dict, count: int) -> tuple[int, bool]:
    """last_account. Missing means 1 without rewrite. Bad value becomes 1 and rewrite."""
    if "last_account" not in obj:
        return 1, False
    raw = obj["last_account"]
    if isinstance(raw, int) and not isinstance(raw, bool) and 1 <= raw <= count:
        return raw, False
    return 1, True


def _account_from_json(line_no: int, item: object) -> tuple[AccountRecord, bool]:
    if not isinstance(item, dict):
        raise WalletFileError(f"line {line_no}: an account must be an object")
    balances: dict[str, dict] = {}
    changed = False
    raw_balances = item.get("balances") or {}
    if not isinstance(raw_balances, dict):
        raise WalletFileError(f"line {line_no}: balances must be an object")
    for key, value in raw_balances.items():
        if not isinstance(key, str) or not isinstance(value, dict):
            continue
        parsed, upgraded = _balance_from_json(value)
        if parsed is None:
            continue
        balances[key] = parsed
        changed = changed or upgraded
    transactions = _transactions_from_json(line_no, item.get("transactions"))
    checked = item.get("checked") or {}
    if not isinstance(checked, dict):
        checked = {}
    return AccountRecord(
        balances=balances,
        transactions=transactions,
        btc_block=_block(checked.get("btc_block")),
        eth_block=_block(checked.get("eth_block")),
        btc_synced=_stamp(checked.get("btc_synced")),
        eth_synced=_stamp(checked.get("eth_synced")),
        usdt_synced=_stamp(checked.get("usdt_synced")),
        trx_block=_block(checked.get("trx_block")),
        trx_synced=_stamp(checked.get("trx_synced")),
        usdt_trx_synced=_stamp(checked.get("usdt_trx_synced")),
        tokens=_tokens_from_json(line_no, item.get("tokens")),
        order=_order_from_json(item.get("order")),
    ), changed


def _order_from_json(raw: object) -> list[str]:
    """Row order. Bad keys are skipped."""
    if not isinstance(raw, list):
        return []
    found: list[str] = []
    for item in raw:
        if isinstance(item, str) and item and item not in found:
            found.append(item)
    return found


def _tokens_from_json(line_no: int, raw: object) -> list[dict]:
    """Added tokens. Bad entries are skipped."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise WalletFileError(f"line {line_no}: tokens must be a list")
    found: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        symbol = item.get("symbol")
        address = item.get("address")
        decimals = item.get("decimals")
        if not isinstance(symbol, str) or not symbol.strip():
            continue
        if not isinstance(address, str):
            continue
        network = str(item.get("network") or "").strip().lower()
        if network in ("tron", "trx"):
            if not is_valid_address("tron", address):
                continue
            network = "tron"
        elif address.startswith("0x"):
            network = ""
        else:
            continue
        if not isinstance(decimals, int) or isinstance(decimals, bool):
            continue
        if not 0 <= decimals <= 36:
            continue
        saved = {"symbol": symbol.strip(), "address": address, "decimals": decimals}
        if network:
            saved["network"] = network
        stamp = _stamp(item.get("synced"))
        if stamp:
            saved["synced"] = stamp
        found.append(saved)
    return found


def _balance_from_json(value: dict) -> tuple[dict | None, bool]:
    """New form is two strings. Old glued form is converted."""
    usd = value.get("usd")
    amount = value.get("amount_base")
    if isinstance(usd, str) and isinstance(amount, str):
        parsed = {"usd": usd, "amount_base": amount}
        stamp = _stamp(value.get("synced"))
        if stamp:
            parsed["synced"] = stamp
        return parsed, False
    text = value.get("text")
    raw = value.get("amount_base")
    if isinstance(text, str) and isinstance(raw, int) and not isinstance(raw, bool):
        split = _split_old_money(text)
        if split is not None:
            return {"usd": split[0], "amount_base": split[1]}, True
    return None, False


def _split_old_money(text: str) -> tuple[str, str] | None:
    """"16.50$ 0.00038475BTC" → ("16.50", "0.00038475")."""
    if "$" not in text:
        return None
    usd, rest = text.split("$", 1)
    rest = rest.strip()
    end = len(rest)
    while end > 0 and rest[end - 1].isalpha():
        end -= 1
    amount = rest[:end].strip()
    if not usd.strip() or not amount:
        return None
    return usd.strip(), amount


def _transactions_from_json(line_no: int, raw: object) -> dict:
    """Old empty list becomes {}. Now coin → transaction list."""
    if raw is None or raw == []:
        return {}
    if isinstance(raw, list):
        return {}
    if not isinstance(raw, dict):
        raise WalletFileError(f"line {line_no}: transactions must be an object")
    cleaned: dict[str, list] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or not isinstance(value, list):
            continue
        rows = [item for item in value if isinstance(item, dict)]
        cleaned[key] = rows
    return cleaned


def _stamp(value: object) -> str | None:
    """"DD.MM.YYYY HH:MM" or None. Bad strings are dropped."""
    if not isinstance(value, str):
        return None
    try:
        datetime.strptime(value, "%d.%m.%Y %H:%M")
    except ValueError:
        return None
    return value


def _block(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


def monero_address_count(wallet: Wallet, account: int) -> int:
    """Address count. Index 0 always exists."""
    accounts = wallet.monero.get("accounts") if isinstance(wallet.monero, dict) else None
    if not isinstance(accounts, dict):
        return 1
    body = accounts.get(f"account{account}")
    if not isinstance(body, dict):
        return 1
    count = body.get("addresses")
    if isinstance(count, int) and not isinstance(count, bool) and count >= 1:
        return count
    return 1


def monero_account_indexes(wallet: Wallet) -> list[int]:
    """Monero account indexes. Empty if Monero was never opened."""
    accounts = wallet.monero.get("accounts") if isinstance(wallet.monero, dict) else None
    if not isinstance(accounts, dict):
        return []
    found = []
    for key in accounts:
        match = re.fullmatch(r"account(\d+)", key) if isinstance(key, str) else None
        if match is not None:
            found.append(int(match.group(1)))
    return sorted(set(found))


def _monero_from_json(raw: object) -> tuple[dict, bool]:
    """monero key. Missing means empty without rewrite. Bad keys are dropped and rewrite."""
    if raw is None:
        return {}, False
    if not isinstance(raw, dict):
        return {}, True
    changed = False
    body = {key: value for key, value in raw.items() if key != "accounts"}
    accounts_raw = raw.get("accounts")
    accounts: dict[str, dict] = {}
    if accounts_raw is None:
        pass
    elif not isinstance(accounts_raw, dict):
        changed = True
    else:
        for key, value in accounts_raw.items():
            if not isinstance(key, str) or re.fullmatch(r"account\d+", key) is None:
                changed = True
                continue
            if not isinstance(value, dict):
                changed = True
                continue
            accounts[key] = dict(value)
    if accounts:
        body["accounts"] = accounts
    elif "accounts" in raw:
        body["accounts"] = {}
    scan = body.get("scan")
    if scan is not None and not isinstance(scan, str):
        body.pop("scan", None)
        changed = True
    height = body.get("scan_height")
    if height is not None and (isinstance(height, bool) or not isinstance(height, int) or height < 0):
        body.pop("scan_height", None)
        changed = True
    restore = body.get("restore_height")
    if restore is not None and (isinstance(restore, bool) or not isinstance(restore, int) or restore < 0):
        body.pop("restore_height", None)
        changed = True
    from_date = body.get("restore_from_date")
    if from_date is not None and not isinstance(from_date, bool):
        body.pop("restore_from_date", None)
        changed = True
    return body, changed


def _wallet_to_json(wallet: Wallet) -> dict:
    body = {
        "id": wallet.id,
        "name": wallet.name,
        "mnemonic": wallet.phrase,
        "created": wallet.created,
        "last_account": wallet.last_account,
        "accounts": [_account_to_json(record) for record in wallet.details],
    }
    if wallet.monero:
        body["monero"] = wallet.monero
    return body


def _account_to_json(record: AccountRecord) -> dict:
    body = {
        "balances": record.balances,
        "transactions": record.transactions,
        "checked": {
            "btc_block": record.btc_block,
            "eth_block": record.eth_block,
            "trx_block": record.trx_block,
            "btc_synced": record.btc_synced,
            "eth_synced": record.eth_synced,
            "usdt_synced": record.usdt_synced,
            "trx_synced": record.trx_synced,
            "usdt_trx_synced": record.usdt_trx_synced,
        },
    }
    if record.tokens:
        body["tokens"] = record.tokens
    if record.order:
        body["order"] = record.order
    return body


def _parse_legacy(line_no: int, line: str) -> Wallet:
    parts = line.split()
    if len(parts) < 2 + min(_PHRASE_LENGTHS):
        raise WalletFileError(
            f"line {line_no}: name, mnemonic words and account count are required"
        )
    name = parts[0]
    count_text = parts[-1]
    words = parts[1:-1]
    if validate_name(name, []) is not None:
        raise WalletFileError(f"line {line_no}: the wallet name is written incorrectly")
    if len(words) not in _PHRASE_LENGTHS:
        raise WalletFileError(
            f"line {line_no}: the phrase has {len(words)} words, expected 12, 15, 18, 21 or 24"
        )
    if not count_text.isdigit() or int(count_text) < 1:
        raise WalletFileError(f"line {line_no}: account count must be 1 or more")
    return Wallet(name, " ".join(words), int(count_text), created=LEGACY_CREATED)
