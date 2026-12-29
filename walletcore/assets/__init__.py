"""Coin handler registry. handler_for(row) picks by Holding.key and network."""

from __future__ import annotations

from pychainlib.chain import BSC, ETHEREUM

from .base import AssetHandler, Draft, SendForm, SendRequest
from .bitcoin import BitcoinAsset
from .evm import Erc20Asset, EvmNativeAsset
from .tron import Trc20Asset, TrxAsset

NATIVE: dict[str, AssetHandler] = {
    "btc": BitcoinAsset(),
    "eth": EvmNativeAsset(ETHEREUM),
    "bnb": EvmNativeAsset(BSC),
    "trx": TrxAsset(),
}
TOKENS: dict[str, AssetHandler] = {
    "ethereum": Erc20Asset(ETHEREUM),
    "tron": Trc20Asset(),
}


def handler_for(row) -> AssetHandler:
    """Handler for the row. Unknown row raises KeyError."""
    handler = NATIVE.get(row.key)
    if handler is not None:
        return handler
    if row.contract or row.key == "usdt":
        return TOKENS[row.network]
    raise KeyError(f"no handler for row {row.key}")


__all__ = [
    "AssetHandler", "Draft", "SendForm", "SendRequest", "handler_for", "NATIVE", "TOKENS",
    "BitcoinAsset", "EvmNativeAsset", "Erc20Asset", "TrxAsset", "Trc20Asset",
]
