"""Address history load, file rows, and panel text."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from pychainlib import CryptoCore
from pychainlib.chain import ETHEREUM, TRON, Token
from pychainlib.tx import from_base_units

from ..runtime.journal import log_error, log_service

#: Concurrent Bitcoin address history requests.
BTC_HISTORY_CONCURRENCY = 8


async def load_history(ctx, row) -> list[dict]:
    """Transaction list for the row. Empty means none."""
    from ..assets import handler_for

    items = await handler_for(row).history(ctx, row)
    log_service(f"history.load_history() {row.symbol} done, {len(items)}")
    return items


async def load_tron_token_histories(ctx, address: str) -> dict[str, list[dict]]:
    """All TRC-20 of the address. Key is the contract as the indexer writes it."""
    log_service(f"history.load_tron_token_histories() {address}")
    txs = await ctx.clients.tron.get_address_token_transactions(address)
    grouped: dict[str, list[dict]] = {}
    for tx in txs:
        grouped.setdefault(tx.contract, []).append(tron_token_item(tx))
    log_service(f"history.load_tron_token_histories() done, contracts {len(grouped)}")
    return grouped


async def load_token_histories(ctx, address: str,
                               tokens: list[tuple[str, str, int]]) -> tuple[dict[str, list[dict]], set[str]]:
    """All ERC-20 of the address. Second item is contracts that failed."""
    log_service(f"history.load_token_histories() {address}, tokens {len(tokens)}")
    specs = [Token(symbol, contract, decimals) for symbol, contract, decimals in tokens]
    batch = await ctx.clients.eth.get_address_token_transactions(address, specs)
    ready = {contract: [eth_item(tx) for tx in txs] for contract, txs in batch.items.items()}
    line = (
        f"history.load_token_histories() done, contracts {len(ready)}, "
        f"no answer {len(batch.failed)}"
    )
    if batch.failed:
        log_error(line)
    else:
        log_service(line)
    return ready, set(batch.failed)


def history_cards(symbol: str, items: list[dict] | None,
                  book: dict[str, str] | None = None,
                  ticker: str | None = None,
                  decimals: int | None = None,
                  account: int | None = None) -> list[dict]:
    """Feed cards. account decides incoming vs outgoing when both sides are ours."""
    book = book or {}
    items = _without_empty(symbol, items, book)
    if not items:
        return []
    cards: list[dict] = []
    if symbol == "btc":
        for item in items:
            cards.append(_btc_card(item, book, account))
        return cards
    if decimals is None:
        if symbol == "usdt":
            decimals = ETHEREUM.token("USDT").decimals
        elif symbol == "trx":
            decimals = TRON.decimals
        else:
            decimals = ETHEREUM.decimals
    if ticker is None:
        ticker = {"usdt": "USDT", "trx": "TRX"}.get(symbol, "ETH")
    for item in items:
        cards.append(_coin_card(item, decimals, ticker, book, account))
    return cards


def render_history(symbol: str, items: list[dict] | None,
                    book: dict[str, str] | None = None,
                    synced: str | None = None,
                    ticker: str | None = None,
                    decimals: int | None = None) -> str:
    """Panel text. book labels our addresses. synced is "DD.MM.YYYY HH:MM"."""
    if symbol not in ("eth", "usdt", "btc", "trx") and not ticker:
        return "Transactions\nHistory is available only for ETH, USDT, BTC and TRX."
    head = "Transactions"
    if synced:
        head += f"\nUpdated {synced}"
    items = _without_empty(symbol, items, book or {})
    if not items:
        return head + "\nnothing"
    if symbol == "btc":
        lines = [_btc_line(item, book or {}) for item in items]
    else:
        if decimals is None:
            if symbol == "usdt":
                decimals = ETHEREUM.token("USDT").decimals
            elif symbol == "trx":
                decimals = TRON.decimals
            else:
                decimals = ETHEREUM.decimals
        if ticker is None:
            ticker = {"usdt": "USDT", "trx": "TRX"}.get(symbol, "ETH")
        lines = [_eth_line(item, decimals, ticker, book or {}) for item in items]
    return head + "\n" + "\n\n".join(lines)


def tron_token_item(tx) -> dict:
    """Token row. Amount is in value_wei; decimals come from the table row."""
    return {
        "hash": tx.tx_hash,
        "from": tx.sender,
        "to": tx.recipient,
        "value_wei": tx.amount,
        "timestamp": tx.timestamp,
        "ok": tx.success,
        "block": tx.block_number,
    }


def trx_item(tx) -> dict:
    """ETH-shaped row. value_wei is sun."""
    return {
        "hash": tx.tx_hash,
        "from": tx.sender,
        "to": tx.recipient,
        "value_wei": tx.value_sun,
        "timestamp": tx.timestamp,
        "ok": tx.success,
        "block": tx.block_number,
    }


def eth_item(tx) -> dict:
    return {
        "hash": tx.tx_hash,
        "from": tx.sender,
        "to": tx.recipient,
        "value_wei": tx.value_wei,
        "timestamp": tx.timestamp,
        "ok": tx.success,
        "block": tx.block_number,
    }


async def btc_items(client, addresses: list[str]) -> list[dict]:
    """Transactions of used addresses. Same txid is one row."""
    gate = asyncio.Semaphore(BTC_HISTORY_CONCURRENCY)

    async def one(address: str):
        async with gate:
            return await client.get_transactions(address)

    pages = await asyncio.gather(*(one(address) for address in addresses))
    found: dict[str, dict] = {}
    order: list[dict] = []
    for txs in pages:
        for tx in txs:
            item = found.get(tx.txid)
            if item is None:
                item = _btc(tx)
                found[tx.txid] = item
                order.append(item)
    order.sort(key=lambda item: (item.get("confirmed") is True, -(item.get("block") or 0)))
    return order


def _btc(tx) -> dict:
    return {
        "txid": tx.txid,
        "confirmed": tx.confirmed,
        "block": tx.block_height,
        "time": tx.block_time,
        "fee_sats": tx.fee_sats,
        "inputs": [_move(item) for item in tx.inputs],
        "outputs": [_move(item) for item in tx.outputs],
    }


def _move(item) -> dict:
    return {"address": item.address, "sats": item.value_sats}


def _clock(seconds: object) -> str:
    if not isinstance(seconds, int):
        return "-"
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%d %H:%M")


def our_eth_addresses(phrase: str, accounts: int) -> dict[str, str]:
    """ETH address book. Keys stored as given and lowercased. Phrase is not logged."""
    core = CryptoCore.from_mnemonic(phrase)
    book: dict[str, str] = {}
    total = accounts if accounts > 0 else 1
    for number in range(total):
        address = core.account("eth", number).address
        label = f"account {number + 1}"
        book[address] = label
        book[address.lower()] = label
    return book


def our_tron_addresses(phrase: str, accounts: int) -> dict[str, str]:
    """TRX address book. Phrase is not logged."""
    core = CryptoCore.from_mnemonic(phrase)
    book: dict[str, str] = {}
    total = accounts if accounts > 0 else 1
    for number in range(total):
        address = core.account("tron", number).address
        book[address] = f"account {number + 1}"
    return book


def _eth_line(item: dict, decimals: int, ticker: str, book: dict[str, str]) -> str:
    status = "ok" if item.get("ok") else "failed"
    amount = from_base_units(int(item.get("value_wei") or 0), decimals)
    text = format(amount, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return (
        f"{_clock(item.get('timestamp'))}  {status}  {text or '0'} {ticker}\n"
        f"{_party(item.get('from'), book)} -> {_party(item.get('to'), book)}\n"
        f"{item.get('hash') or ''}"
    )


def _party(address: object, book: dict[str, str]) -> str:
    """Address plus our label, or "not ours"."""
    if not address:
        return "—"
    text = str(address)
    mark = book.get(text) or book.get(text.lower()) or "not ours"
    return f"{text} ({mark})"


def _without_empty(symbol: str, items: list[dict] | None, book: dict[str, str]) -> list[dict]:
    """Drop zero-amount bait transfers. Zero native from our address is kept (contract call)."""
    if not items or symbol == "btc":
        return list(items or [])
    token = symbol in ("usdt", "usdt-trx") or symbol.startswith(("erc20:", "trc20:"))
    return [
        item for item in items
        if int(item.get("value_wei") or 0) != 0
        or (not token and _label(item.get("from"), book))
    ]


def _label(address: object, book: dict[str, str]) -> str:
    text = str(address or "")
    return book.get(text) or book.get(text.lower()) or ""


def _is_mine(address: object, book: dict[str, str], account: int | None) -> bool:
    """True if the address belongs to the open account. account=None means any of ours."""
    label = _label(address, book)
    if account is None:
        return bool(label)
    return label == f"account {account}" or label.startswith(f"account {account},")


def _coin_card(item: dict, decimals: int, ticker: str, book: dict[str, str],
               account: int | None = None) -> dict:
    amount = from_base_units(int(item.get("value_wei") or 0), decimals)
    text = format(amount, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    sender = str(item.get("from") or "")
    recipient = str(item.get("to") or "")
    outgoing = _is_mine(sender, book, account)
    other = recipient if outgoing else sender
    mark = _label(other, book)
    if outgoing:
        title = f"Sent {ticker}"
        subtitle = f"To {other or '—'}"
    else:
        title = f"Received {ticker}"
        subtitle = f"From {other or '—'}"
    if mark:
        subtitle = f"{subtitle} · {mark}"
    stamp = item.get("timestamp")
    return {
        "day": _day(stamp),
        "title": title,
        "subtitle": subtitle,
        "copy": other,
        "amount": f"{'-' if outgoing else '+'}{text or '0'} {ticker}",
        "incoming": not outgoing,
        "ok": bool(item.get("ok", True)),
    }


def _btc_card(item: dict, book: dict[str, str], account: int | None = None) -> dict:
    inputs = item.get("inputs") or []
    outputs = item.get("outputs") or []
    spent = any(_is_mine(side.get("address"), book, account) for side in inputs)
    received = 0
    sent = 0
    other = ""
    for side in outputs:
        address = side.get("address") or ""
        sats = int(side.get("sats") or 0)
        mine = _is_mine(address, book, account)
        if spent:
            # Skip change outputs when counting sent amount.
            if mine and _label(address, book).endswith("change"):
                continue
            sent += sats
            other = other or address
        elif mine:
            received += sats
    if not spent:
        other = next((side["address"] for side in inputs if side.get("address")), "")
    if spent:
        title = "Sent BTC"
        subtitle = f"To {other}" if other else "Outgoing transfer"
        amount = f"-{_sats_plain(sent)} BTC"
        incoming = False
    else:
        title = "Received BTC"
        subtitle = f"From {other}" if other else "Incoming transfer"
        amount = f"+{_sats_plain(received)} BTC"
        incoming = True
    return {
        "day": _day(item.get("time")),
        "title": title,
        "subtitle": subtitle,
        "copy": other,
        "amount": amount,
        "incoming": incoming,
        "ok": True,
    }


def _sats_plain(value: int) -> str:
    text = format(from_base_units(int(value or 0), 8), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def monero_account_cards(outputs: list[dict], account: int, labels: dict[str, str]) -> list[dict]:
    """Cards of one Monero account. Counterparty address is unknown on chain."""
    incoming: dict[str, dict] = {}
    outgoing: dict[str, dict] = {}
    for item in outputs:
        if int(item.get("account") or 0) != account:
            continue
        tx_hash = str(item.get("tx_hash") or "")
        row = incoming.setdefault(tx_hash, {
            "amount": 0,
            "timestamp": item.get("timestamp"),
            "height": item.get("height"),
            "confirmed": bool(item.get("confirmed")),
            "spent": True,
            "linked": True,
            "parties": [],
        })
        row["amount"] += int(item.get("amount") or 0)
        row["spent"] = row["spent"] and bool(item.get("spent"))
        row["linked"] = row["linked"] and bool(item.get("spent_tx_hash"))
        address = str(item.get("address") or "")
        mark = labels.get(address) or f"#{item.get('subaddress')}"
        party = (address, mark)
        if party not in row["parties"]:
            row["parties"].append(party)
        spent_hash = str(item.get("spent_tx_hash") or "")
        if not spent_hash:
            continue
        sent = outgoing.setdefault(spent_hash, {
            "spent": 0,
            "change": 0,
            "fee": int(item.get("spent_fee") or 0),
            "timestamp": item.get("spent_timestamp"),
            "height": item.get("spent_height"),
            "confirmed": item.get("spent_height") is not None,
            "parties": [],
        })
        sent["spent"] += int(item.get("amount") or 0)
        if party not in sent["parties"]:
            sent["parties"].append(party)
    for item in outputs:
        if int(item.get("account") or 0) != account:
            continue
        spent_hash = str(item.get("tx_hash") or "")
        if spent_hash in outgoing:
            outgoing[spent_hash]["change"] += int(item.get("amount") or 0)
    cards = []
    for tx_hash, row in incoming.items():
        parties = row["parties"]
        first_address, first_mark = parties[0] if parties else ("", "")
        names = ", ".join(mark for _address, mark in parties) or "unknown"
        shown = _compact(first_address) if len(parties) == 1 else names
        subtitle = f"From unknown · To {shown} · {names}"
        if row["spent"] and not row["linked"]:
            subtitle = f"{subtitle} · spent"
        if not row["confirmed"]:
            subtitle = f"{subtitle} · pending"
        amount = _xmr_text(row["amount"])
        cards.append({
            "day": _day(row["timestamp"]),
            "height": row["height"],
            "title": "Received XMR",
            "subtitle": subtitle,
            "copy": first_address or tx_hash,
            "amount": f"+{amount} XMR",
            "incoming": True,
            "ok": True,
        })
    for tx_hash, row in outgoing.items():
        parties = row["parties"]
        first_address = parties[0][0] if parties else ""
        names = ", ".join(mark for _address, mark in parties) or "unknown"
        shown = _compact(first_address) if len(parties) == 1 else names
        left = max(0, int(row["spent"]) - int(row["change"]))
        subtitle = f"From {shown} · {names} · To unknown"
        if row["fee"]:
            subtitle = f"{subtitle} · fee {_xmr_text(row['fee'])}"
        if not row["confirmed"]:
            subtitle = f"{subtitle} · pending"
        cards.append({
            "day": _day(row["timestamp"]),
            "height": row["height"],
            "title": "Sent XMR",
            "subtitle": subtitle,
            "copy": tx_hash,
            "amount": f"-{_xmr_text(left)} XMR",
            "incoming": False,
            "ok": True,
        })
    cards.sort(key=lambda item: (
        item.get("height") is None,
        -(item.get("height") or 0),
        0 if item.get("incoming") else 1,
        item.get("title") or "",
    ))
    for item in cards:
        item.pop("height", None)
    return cards


def _compact(address: str) -> str:
    if len(address) <= 8:
        return address or "—"
    return f"{address[:4]}...{address[-4:]}"


def _xmr_text(amount: int) -> str:
    whole, frac = divmod(int(amount), 10**12)
    text = f"{whole}.{frac:012d}".rstrip("0").rstrip(".")
    return text or "0"


def _day(seconds: object) -> str:
    if not isinstance(seconds, int):
        return "No date"
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%d.%m.%Y")


def _btc_line(item: dict, book: dict[str, str]) -> str:
    """BTC panel line. Old records without inputs/outputs show date, block, hash only."""
    if item.get("confirmed"):
        block = f"in block {item.get('block')}"
    else:
        block = "in mempool"
    inputs = item.get("inputs") or []
    outputs = item.get("outputs") or []
    if not inputs and not outputs:
        return "\n".join([_clock(item.get("time")), block, item.get("txid") or ""])
    spent = any(book.get(side.get("address") or "") for side in inputs)
    lines = [_clock(item.get("time"))]
    for side in inputs:
        lines.append(f"from {_who(side.get('address'), book)}  {_sats(side.get('sats'))}")
    payments = []
    changes = []
    for side in outputs:
        address = side.get("address") or ""
        label = book.get(address)
        if label and label.endswith("change"):
            changes.append(side)
        elif not spent and not label:
            changes.append(side)
        else:
            payments.append(side)
    for side in payments:
        lines.append(f"to {_who(side.get('address'), book)}  {_sats(side.get('sats'))}")
    for side in changes:
        lines.append(f"change {_who(side.get('address'), book)}  {_sats(side.get('sats'))}")
    lines.append(f"fee {_sats(item.get('fee_sats'))}")
    lines.append(block)
    lines.append(item.get("txid") or "")
    return "\n".join(lines)


def _who(address: object, book: dict[str, str]) -> str:
    if not address:
        return "block reward"
    mark = book.get(str(address)) or "not ours"
    return f"{address} ({mark})"


def _sats(value: object) -> str:
    text = format(from_base_units(int(value or 0), 8), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return f"{text or '0'} BTC"
