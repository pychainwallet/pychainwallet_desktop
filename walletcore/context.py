"""Process-lifetime wallet context: portfolio, board, health, clients."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

from pychainlib.chain import (
    BITCOIN, ETHEREUM, TRON, EsploraClient, EvmChain, EvmClient, JsonRpcTransport, RestTransport, TronClient,
)

from .runtime.journal import log_service, traced_client
from .runtime.net_health import Health
from .account.portfolio import Portfolio
from .transfer.status import TransferBoard

#: Pause after each TRON request. TronGrid without a key throttles.
TRON_REQUEST_GAP = 2.0


class WalletClients:
    """Network clients. Injected clients are not closed by aclose()."""

    def __init__(self, health: Health | None = None, *, eth: EvmClient | None = None,
                 btc: EsploraClient | None = None, tron: TronClient | None = None,
                 http: httpx.AsyncClient | None = None,
                 evm: dict[str, EvmClient] | None = None) -> None:
        self._health = health
        self._evm: dict[str, EvmClient] = dict(evm or {})
        if eth is not None:
            self._evm[ETHEREUM.name] = eth
        self._btc, self._tron, self._http = btc, tron, http
        self._own: list[Any] = []

    def evm(self, chain: EvmChain = ETHEREUM) -> EvmClient:
        """One EVM client per network."""
        client = self._evm.get(chain.name)
        if client is None:
            client = EvmClient(chain, JsonRpcTransport(chain.rpc_urls, client=self._traced()))
            log_service(f"client {chain.name} RPC " + ", ".join(chain.rpc_urls))
            self._evm[chain.name] = client
            self._own.append(client)
        return client

    @property
    def eth(self) -> EvmClient:
        return self.evm(ETHEREUM)

    @property
    def btc(self) -> EsploraClient:
        if self._btc is None:
            self._btc = EsploraClient(BITCOIN, RestTransport(BITCOIN.api_urls, client=self._traced()))
            log_service("client BTC API " + ", ".join(BITCOIN.api_urls))
            self._own.append(self._btc)
        return self._btc

    @property
    def tron(self) -> TronClient:
        if self._tron is None:
            self._tron = TronClient(TRON, RestTransport(
                TRON.api_urls, timeout=TRON.read_timeout, client=self._traced()))
            log_service("client TRX API " + ", ".join(TRON.api_urls))
            self._own.append(self._tron)
        return self._tron

    @property
    def http(self) -> httpx.AsyncClient:
        """Shared httpx for CoinGecko quotes."""
        if self._http is None:
            self._http = self._traced()
            self._own.append(self._http)
        return self._http

    def _traced(self) -> httpx.AsyncClient:
        return traced_client(health=self._health)

    async def aclose(self) -> None:
        """Close clients we created. Injected clients are left open."""
        own, self._own = self._own, []
        for client in own:
            await client.aclose()


async def _no_history(*_args, **_kwargs):
    return []


@dataclass
class AppContext:
    portfolio: Portfolio = field(default_factory=Portfolio)
    board: TransferBoard = field(default_factory=TransferBoard)
    health: Health = field(default_factory=Health)
    clients: WalletClients | None = None
    tron_gap: float = TRON_REQUEST_GAP
    copy_text: Callable[[str], bool] = lambda _text: False
    require_password: bool = True
    # None means the real services, set in __post_init__.
    loader: Callable[..., Awaitable[None]] | None = None
    history: Callable[[Any], Awaitable[list]] | None = None
    token_history: Callable[..., Awaitable[tuple[dict, set]]] | None = None
    tron_token_history: Callable[[str], Awaitable[dict]] | None = None
    chart: Callable[..., Awaitable[list]] | None = None

    def __post_init__(self) -> None:
        from .account import balances, history

        if self.clients is None:
            self.clients = WalletClients(self.health)
        if self.loader is None:
            self.loader = balances.fill_balances
        if self.history is None:
            self.history = lambda row: history.load_history(self, row)
        if self.token_history is None:
            self.token_history = lambda address, specs: history.load_token_histories(self, address, specs)
        if self.tron_token_history is None:
            self.tron_token_history = lambda address: history.load_tron_token_histories(self, address)
        if self.chart is None:
            self.chart = lambda symbol, days: _load_chart(self, symbol, days)

    @classmethod
    def offline(cls, **overrides) -> "AppContext":
        """No live network, no password. Caller must pass clients or the first request hits real nodes."""
        defaults: dict[str, Any] = dict(
            tron_gap=0.0,
            copy_text=lambda _text: True,
            require_password=False,
            history=_no_history,
            token_history=_offline_tokens,
            tron_token_history=_offline_tron_tokens,
            chart=_offline_chart,
        )
        defaults.update(overrides)
        return cls(**defaults)

    async def aclose(self) -> None:
        if self.clients is not None:
            await self.clients.aclose()


async def _offline_tokens(_address, _specs=None) -> tuple[dict, set]:
    return {}, set()


async def _offline_tron_tokens(_address) -> dict:
    return {}


async def _offline_chart(_symbol, _days=7) -> list:
    return []


async def _load_chart(ctx, symbol: str, days: int) -> list[tuple[int, str]]:
    """Chart points from CoinGecko. Price values as strings."""
    from pychainlib.chain import usd_chart, usd_token_chart

    kind, _, contract = symbol.partition(":")
    if contract:
        network = "tron" if kind == "trc20" else "ethereum"
        points = await usd_token_chart(network, contract, days=days, client=ctx.clients.http)
    else:
        points = await usd_chart(symbol, days=days, client=ctx.clients.http)
    log_service(f"chart {symbol} {days}d, points {len(points)}")
    return [(stamp, format(price, "f")) for stamp, price in points]
