"""Bitcoin account scan labels. Scan itself is pychainlib.chain.scan_account. GAP is 5."""

from __future__ import annotations

from pychainlib import CryptoCore
from pychainlib.chain import DEFAULT_MAX_INDEX, BtcAccountScan, BtcAddressInfo, EsploraClient
from pychainlib.chain import scan_account as scan_bitcoin_account
from pychainlib.tx import from_base_units

#: Empty addresses in a row before stopping.
GAP = 5
#: Branch walk cap. See scan.truncated.
MAX_INDEX = DEFAULT_MAX_INDEX
_LABEL_DEPTH = GAP * 5

BtcScan = BtcAccountScan
BtcSpot = BtcAddressInfo


def our_addresses(phrase: str, accounts: int, depth: int = _LABEL_DEPTH) -> dict[str, str]:
    """Local address book: "account N, receive/change". depth is indexes per branch."""
    core = CryptoCore.from_mnemonic(phrase)
    book: dict[str, str] = {}
    for account in range(accounts if accounts > 0 else 1):
        for change, role in ((False, "receive"), (True, "change")):
            for index in range(depth):
                address = core.account("btc", account, index=index, change=change).address
                book.setdefault(address, f"account {account + 1}, {role}")
    return book


def branch_cards(scan: BtcScan) -> list[dict]:
    """Branch rows: role, path, address, remainder."""
    rows: list[dict] = []
    for role, spots in (("Receive", scan.receive), ("Change", scan.change)):
        for spot in spots:
            rows.append({
                "role": role,
                "path": spot.path(scan.account_index),
                "address": spot.address,
                "amount": f"{_native(spot.sats)} BTC",
            })
    return rows


def format_branches(scan: BtcScan) -> str:
    """Receive and change branch text."""
    lines = ["Receive", *_lines(scan, scan.receive), "Change", *_lines(scan, scan.change)]
    if scan.truncated:
        lines.append(f"Scan stopped at address {MAX_INDEX}: the total may be incomplete.")
    return "\n".join(lines)


def scan_depth(scan: BtcScan | None) -> int:
    """Label depth: deepest scan index plus GAP."""
    if scan is None:
        return _LABEL_DEPTH
    deepest = max((spot.index for spot in (*scan.receive, *scan.change)), default=0)
    return max(_LABEL_DEPTH, deepest + GAP + 1)


async def scan_account(phrase: str, account_index: int, client: EsploraClient) -> BtcScan:
    """Scan both branches with GAP. Phrase is not logged."""
    core = CryptoCore.from_mnemonic(phrase)
    return await scan_bitcoin_account(client, core, account_index, gap=GAP, max_index=MAX_INDEX)


def _lines(scan: BtcScan, spots) -> list[str]:
    return [
        f"  {spot.path(scan.account_index)}  {spot.address}  {_native(spot.sats)} BTC"
        for spot in spots
    ]


def _native(sats: int) -> str:
    text = format(from_base_units(sats, 8), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"
