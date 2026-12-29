"""Coin names and logos from ui/assets/trustwallet."""

from __future__ import annotations

import json
from pathlib import Path

from walletcore import Holding

_ROOT = Path(__file__).resolve().parent / "assets" / "trustwallet" / "blockchains"

# Wallet network name → Trust Wallet folder.
_CHAIN = {
    "bitcoin": "bitcoin",
    "btc": "bitcoin",
    "ethereum": "ethereum",
    "eth": "ethereum",
    "tron": "tron",
    "trx": "tron",
    "solana": "solana",
    "sol": "solana",
    "smartchain": "smartchain",
    "bsc": "smartchain",
    "bnb": "smartchain",
    "monero": "monero",
    "xmr": "monero",
}

# Built-in ETH USDT has no contract on the row.
_ETH_USDT = "0xdAC17F958D2ee523a2206206994597C13D831ec7"

_NAME_FALLBACK = {
    "btc": "Bitcoin",
    "eth": "Ethereum",
    "usdt": "Tether",
    "trx": "TRON",
    "usdt-trx": "Tether",
}


def chain_folder(network: str) -> str | None:
    return _CHAIN.get((network or "").lower())


def chain_logo(network: str) -> Path | None:
    """Network logo.png, or None if missing."""
    folder = chain_folder(network)
    if folder is None:
        return None
    path = _ROOT / folder / "info" / "logo.png"
    return path if path.is_file() else None


def chain_name(network: str) -> str:
    """Name from info.json, or the network name if missing."""
    folder = chain_folder(network)
    if folder is None:
        return network
    name = _read_name(_ROOT / folder / "info" / "info.json")
    return name or network


def logo_path(row: Holding) -> Path | None:
    """logo.png for an account row, or None if missing."""
    folder = chain_folder(row.network)
    if folder is None:
        return None
    contract = row.contract
    if row.key == "usdt":
        contract = _ETH_USDT
    if contract:
        found = _asset_file(folder, contract, "logo.png")
        if found is not None:
            return found
        return None
    path = _ROOT / folder / "info" / "logo.png"
    return path if path.is_file() else None


def asset_name(row: Holding) -> str:
    """Display name, or the ticker if the catalog file is missing."""
    folder = chain_folder(row.network)
    contract = row.contract
    if row.key == "usdt":
        contract = _ETH_USDT
    if folder is not None:
        info = None
        if contract:
            info = _asset_file(folder, contract, "info.json")
        else:
            candidate = _ROOT / folder / "info" / "info.json"
            info = candidate if candidate.is_file() else None
        name = _read_name(info)
        if name:
            return name
    return _NAME_FALLBACK.get(row.key, row.symbol)


def asset_subtitle(row: Holding) -> str:
    """Ticker and network, so two USDT rows differ."""
    network = {
        "bitcoin": "Bitcoin",
        "ethereum": "Ethereum",
        "tron": "TRON",
        "solana": "Solana",
        "smartchain": "BNB Smart Chain",
        "bsc": "BNB Smart Chain",
        "monero": "Monero",
        "xmr": "Monero",
    }.get(row.network, row.network)
    return f"{row.symbol} · {network}"


def _asset_file(folder: str, contract: str, filename: str) -> Path | None:
    assets = _ROOT / folder / "assets"
    direct = assets / contract / filename
    if direct.is_file():
        return direct
    if not assets.is_dir():
        return None
    needle = contract.lower()
    for child in assets.iterdir():
        if child.name.lower() == needle:
            path = child / filename
            return path if path.is_file() else None
    return None


def _read_name(path: Path | None) -> str | None:
    if path is None:
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    name = str(data.get("name") or "").strip()
    return name or None
