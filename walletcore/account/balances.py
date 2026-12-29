"""Account addresses and balances. holdings_for is local. fill_balances is async."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP

from pychainlib import CryptoCore, is_valid_address
from pychainlib.chain import ETHEREUM, TRON, COINGECKO_IDS, usd_prices, usd_token_price
from pychainlib.tx import AmountError, from_base_units, to_base_units

from ..runtime.journal import is_dev, log_error, log_service
from .totals import parse_usd

log = logging.getLogger("walletcore")

PENDING = "..."
UNAVAILABLE = "n/a"

#: Full library calls per row before "network error".
ATTEMPTS = 3
RETRY_PAUSE = 0.3

#: Freshness of a successful balance, seconds.
CACHE_TTL = 5 * 60


@dataclass(frozen=True)
class HoldingSpec:
    """Registry row: network, symbol, decimals, optional contract."""

    key: str
    account_network: str
    network: str
    symbol: str
    decimals: int
    contract: str | None = None


@dataclass(frozen=True)
class Holding:
    """Account row with computed address."""

    key: str
    network: str
    symbol: str
    address: str
    decimals: int
    # ERC-20/TRC-20 contract. None for native coins and built-in ETH USDT.
    contract: str | None = None


# Built-in rows. Tests index BTC, ETH, USDT by position.
_TRON_USDT = TRON.token("USDT")
HOLDINGS: tuple[HoldingSpec, ...] = (
    HoldingSpec("btc", "btc", "bitcoin", "BTC", 8),
    HoldingSpec("eth", "eth", "ethereum", "ETH", ETHEREUM.decimals),
    HoldingSpec("usdt", "eth", "ethereum", "USDT", ETHEREUM.token("USDT").decimals),
    HoldingSpec("trx", "tron", "tron", "TRX", TRON.decimals),
    HoldingSpec("usdt-trx", "tron", "tron", "USDT", _TRON_USDT.decimals, _TRON_USDT.address),
)
_DEFAULT_KEYS = frozenset(spec.key for spec in HOLDINGS)


def holdings_for(phrase: str, account_index: int = 0, tokens=None) -> list[Holding]:
    """Account addresses. account_index 0 is the first account. Phrase is not logged."""
    log_service(
        f"balances.holdings_for() local, no network, account #{account_index + 1}"
    )
    core = CryptoCore.from_mnemonic(phrase)
    rows: list[Holding] = []
    for spec in HOLDINGS:
        account = core.account(spec.account_network, account_index)
        rows.append(Holding(
            spec.key, spec.network, spec.symbol, account.address, spec.decimals,
            contract=spec.contract,
        ))
        log_service(
            f"balances.holdings_for() {spec.symbol} address {account.address}"
        )
    eth_address = core.account("eth", account_index).address
    tron_address = core.account("tron", account_index).address
    for token in tokens or ():
        address = str(token.get("address") or "")
        symbol = str(token.get("symbol") or "").strip()
        decimals = token.get("decimals")
        if not symbol or not isinstance(decimals, int):
            continue
        if str(token.get("network") or "").lower() in ("tron", "trx"):
            if not is_valid_address("tron", address):
                continue
            rows.append(Holding(
                "trc20:" + address,
                "tron",
                symbol,
                tron_address,
                decimals,
                contract=address,
            ))
        elif address.startswith("0x"):
            rows.append(Holding(
                "erc20:" + address.lower(),
                "ethereum",
                symbol,
                eth_address,
                decimals,
                contract=address,
            ))
        else:
            continue
        log_service(f"balances.holdings_for() {symbol} contract {address}")
    return rows


def apply_order(rows: list[Holding], order) -> list[Holding]:
    """Apply saved order. Unknown keys stay at the end."""
    if not order:
        return rows
    by_key = {row.key: row for row in rows}
    seen: set[str] = set()
    ordered: list[Holding] = []
    for key in order:
        if not isinstance(key, str) or key in seen or key not in by_key:
            continue
        ordered.append(by_key[key])
        seen.add(key)
    for row in rows:
        if row.key not in seen:
            ordered.append(row)
    return ordered


def join_money(usd: str, amount: str, symbol: str) -> str:
    """"20.07 $ 0.000385 BTC"."""
    return f"{usd} $ {amount} {symbol}"


def money_parts(amount_base: int, decimals: int, price: Decimal | None) -> tuple[str, str]:
    """Smallest units → ("20.07", "0.000385"). price=None → usd "n/a"."""
    amount = from_base_units(amount_base, decimals)
    native = _amount_text(amount, decimals)
    if price is None:
        return UNAVAILABLE, native
    usd = (amount * price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return format(usd, "f"), native


def format_money(amount_base: int, decimals: int, price: Decimal, symbol: str) -> str:
    """Smallest units and price → joined money line."""
    usd, native = money_parts(amount_base, decimals, price)
    return join_money(usd, native, symbol)


def shown_amounts(text: str | None) -> tuple[str, str, str | None]:
    """Split a money line. Third value is clipboard amount without ticker."""
    if not text or text == PENDING:
        return PENDING, PENDING, None
    marker = " $ "
    if marker not in text:
        return text, text, None
    usd, rest = text.split(marker, 1)
    amount = rest.rsplit(" ", 1)[0] if " " in rest else rest
    if not amount:
        return text, text, None
    return f"{usd} $", rest, amount


def remember_account(portfolio, name: str, wallet_id: str, account_number: int, rows: list[Holding]):
    """Create or refresh the account snapshot."""
    return portfolio.sync_account(name, wallet_id, account_number, rows)


def cell_label(portfolio, row: Holding) -> str:
    """Last known amount, else error, else "..."."""
    asset = portfolio.find(*portfolio.row_id(row))
    if asset is not None and asset.text:
        return asset.text
    if asset is not None and asset.error:
        return asset.error
    return PENDING


def cell_columns(portfolio, row: Holding) -> tuple[str, str]:
    """USD and native cells. Unaligned. Placeholders land in both."""
    usd, native, _bare = shown_amounts(cell_label(portfolio, row))
    return usd, native


def apply_saved(portfolio, wallet, account_number: int, rows: list[Holding]) -> None:
    """Load file balances without setting fetched_at. Fresh rows are not overwritten."""
    record = wallet.record(account_number)
    shown = 0
    for row in rows:
        saved = record.balances.get(row.key)
        if not saved:
            continue
        asset = portfolio.touch(row)
        if asset.is_fresh(CACHE_TTL):
            continue
        asset.usd = saved["usd"]
        asset.native = saved["amount_base"]
        asset.text = join_money(saved["usd"], saved["amount_base"], row.symbol)
        asset.amount_base = _units(saved["amount_base"], row.decimals)
        asset.synced = saved.get("synced") if isinstance(saved.get("synced"), str) else None
        asset.error = None
        asset.fetched_at = None
        shown += 1
    log_service(
        f"balances.apply_saved() account {account_number}, from file {shown} of {len(rows)}"
    )


def cached_text(portfolio, row: Holding, *, ttl: float | None = None) -> str | None:
    """Fresh amount, or None."""
    if ttl is None:
        ttl = CACHE_TTL
    asset = portfolio.find(*portfolio.row_id(row))
    if asset is None or not asset.is_fresh(ttl):
        return None
    return asset.text


def _units(amount: str, decimals: int) -> int | None:
    """Display amount → smallest units. Bad string returns None."""
    try:
        return to_base_units(amount, decimals)
    except AmountError:
        return None


def _amount_text(amount: Decimal, decimals: int) -> str:
    quantized = amount.quantize(Decimal(10) ** -decimals, rounding=ROUND_DOWN)
    text = format(quantized, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


async def fill_balances(ctx, rows: list[Holding], put, *,
                         force: bool = False,
                         on_ok=None,
                         phrase: str | None = None,
                         account_index: int = 0,
                         gate=None) -> None:
    """Fetch balances and quotes. put(key, text) per row. gate is the TRON lane.

    force=True ignores CACHE_TTL. Row tasks live on the portfolio; cancel of this wait does not cancel them.
    """
    portfolio = ctx.portfolio
    symbols = ", ".join(row.symbol for row in rows)
    log_service(f"balances.fill_balances() start, force={force}, rows: {symbols}")
    needed: list[Holding] = []
    cached: list[str] = []
    for row in rows:
        portfolio.touch(row)
        saved = None if force else cached_text(portfolio, row)
        if saved is None:
            needed.append(row)
        else:
            cached.append(row.symbol)
            put(row.key, saved)
    if cached:
        log_service(f"balances.fill_balances() from cache: {', '.join(cached)}")
    if force:
        log_service(
            "balances.fill_balances() refresh without cache: "
            + ", ".join(row.symbol for row in rows)
        )
    if not needed:
        log_service(f"balances.fill_balances() network not needed, all {len(rows)} rows from cache")
        return

    flying: list[tuple[Holding, asyncio.Task]] = []
    to_start: list[Holding] = []
    for row in needed:
        task = portfolio.flying(*portfolio.row_id(row))
        if task is None:
            to_start.append(row)
        else:
            flying.append((row, task))
    if flying:
        log_service(
            "balances.fill_balances() already in flight: "
            + ", ".join(row.symbol for row, _task in flying)
        )
    if not to_start and flying:
        log_service("balances.fill_balances() no new requests, waiting for ones already started")
        await _deliver(portfolio, put, flying)
        return

    http = ctx.clients.http

    log_service(
        "balances.fill_balances() to network: " + ", ".join(row.symbol for row in to_start)
    )
    log_service("balances.fill_balances() starting asyncio tasks in parallel, not in sequence")
    # Built-in tickers share one quote request. Added tokens are priced by contract.
    priced: list[str] = []
    seen: set[str] = set()
    extra: dict[str, asyncio.Task] = {}
    for row in to_start:
        symbol = row.symbol.upper()
        if row.key in _DEFAULT_KEYS:
            if symbol in seen or symbol not in COINGECKO_IDS:
                continue
            seen.add(symbol)
            priced.append(row.symbol)
            continue
        if row.key in extra or not row.contract:
            continue
        extra[row.key] = _spawn_price(_retry(
            f"quote {row.symbol}",
            lambda row=row: _timed(
                f"quote {row.symbol}",
                usd_token_price(row.network, row.contract, client=http),
            ),
        ))
    if priced:
        label = "quotes " + ",".join(priced)
        log_service("balances.fill_balances() " + label)
        prices = _spawn_price(_retry(
            label,
            lambda: _timed(label, usd_prices(priced, client=http)),
        ))
    else:
        prices = _spawn_price(_no_prices())
    if extra:
        log_service(
            "balances.fill_balances() quotes one by one: " + ", ".join(extra)
        )
    started = time.perf_counter()
    started_rows: list[tuple[Holding, asyncio.Task]] = []
    for row in to_start:
        log_service(f"balances.fill_balances() task {row.symbol} {row.address}")
        row_prices = extra.get(row.key, prices)

        def factory(epoch: int, row: Holding = row, prices=row_prices) -> object:
            return _fetch_row(
                ctx, row, prices, epoch, on_ok,
                phrase=phrase, account_index=account_index, gate=gate,
            )

        started_rows.append((row, portfolio.start(*portfolio.row_id(row), factory)))
    try:
        # shield: cancel of this wait does not cancel the portfolio task.
        await _deliver(portfolio, put, flying + started_rows)
        requests = len(started_rows) + (1 if priced else 0) + len(extra)
        log_service(
            "balances.fill_balances() done: rows %d, requests %d, %.0f ms"
            % (len(started_rows), requests, _ms(started))
        )
    except asyncio.CancelledError:
        log_service("balances.fill_balances() screen left, requests finish in the background")
        raise


async def _deliver(portfolio, put, pairs: list[tuple[Holding, asyncio.Task]]) -> None:
    """Wait each row via shield and call put. Cancel drops the wait only."""

    async def one(row: Holding, task: asyncio.Task) -> None:
        await asyncio.shield(task)
        text = portfolio.cell_text(*portfolio.row_id(row), CACHE_TTL)
        if text is not None:
            put(row.key, text)

    await asyncio.gather(*(one(row, task) for row, task in pairs))


async def _fetch_row(ctx, row: Holding, prices: asyncio.Task, epoch: int, on_ok=None,
                     phrase: str | None = None, account_index: int = 0,
                     gate=None) -> None:
    """One row: ATTEMPTS balance tries, then quote. Errors go to the snapshot. TRON retries go through gate."""
    from ..assets import handler_for

    portfolio = ctx.portfolio
    handler = handler_for(row)
    started = time.perf_counter()

    async def once():
        async def request():
            return await _timed(f"{row.symbol} balance", handler.balance(
                ctx, row, phrase=phrase, account_index=account_index, epoch=epoch))

        if gate is None or handler.lane is None:
            return await request()
        return await gate(request)

    try:
        amount = await _retry(f"{row.symbol} balance", once)
    except asyncio.CancelledError:
        raise
    except Exception as err:
        _trace_or_error("%s no balance %s in %.0f ms" % (row.symbol, type(err).__name__, _ms(started)))
        portfolio.save_error(row, epoch)
        return
    try:
        got = await prices
        price = got if isinstance(got, Decimal) else got.get(row.symbol)
    except asyncio.CancelledError:
        raise
    except Exception as err:
        price = None
        _trace_or_error("%s no quote %s in %.0f ms" % (row.symbol, type(err).__name__, _ms(started)))
    else:
        log.info("%s ready in %.0f ms", row.symbol, _ms(started))
    usd, native = money_parts(amount, row.decimals, price)
    if price is None:
        usd = _known_usd(portfolio.touch(row), amount) or usd
    portfolio.save_ok(row, usd, native, amount, epoch)
    if on_ok is None:
        return
    try:
        on_ok(row)
    except Exception as err:
        log_error(f"balances cache write failed, {type(err).__name__}")


def _known_usd(asset, amount: int) -> str | None:
    """Previous USD if the new quote failed. Rescale if the amount changed."""
    known = parse_usd(asset.usd)
    if known is None or asset.amount_base is None:
        return None
    if asset.amount_base == amount:
        return asset.usd
    if asset.amount_base == 0:
        return None
    usd = known * amount / asset.amount_base
    return format(usd.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "f")


async def _no_prices() -> dict:
    """Empty quote map."""
    return {}


def _spawn_price(work) -> asyncio.Task:
    """Own task so a failed quote is consumed if no row waits on it."""
    task = asyncio.create_task(work)

    def _taken(done: asyncio.Task) -> None:
        if done.cancelled():
            return
        done.exception()

    task.add_done_callback(_taken)
    return task


async def _retry(label: str, call):
    """call() up to ATTEMPTS times. CancelledError is not retried."""
    last: Exception | None = None
    for attempt in range(1, ATTEMPTS + 1):
        try:
            return await call()
        except asyncio.CancelledError:
            raise
        except Exception as err:
            last = err
            log_error(
                f"balances retry {label}: attempt {attempt}/{ATTEMPTS} failed, {type(err).__name__}"
            )
            if attempt == ATTEMPTS:
                raise
            await asyncio.sleep(RETRY_PAUSE)
    raise last if last is not None else RuntimeError(label)


def _trace_or_error(message: str) -> None:
    """DEV: info. PROD: error."""
    if is_dev():
        log.info("%s", message)
        return
    log_error(message)


def _ms(started: float) -> float:
    return (time.perf_counter() - started) * 1000


async def _timed(name: str, awaitable):
    """Log name and elapsed ms for one library call."""
    started = time.perf_counter()
    try:
        result = await awaitable
    except Exception as err:
        _trace_or_error("%s error %s in %.0f ms" % (name, type(err).__name__, _ms(started)))
        raise
    log.info("%s %.0f ms", name, _ms(started))
    return result
