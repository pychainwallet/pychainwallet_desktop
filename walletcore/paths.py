"""Wallet home folder, shared with the desktop app."""

from __future__ import annotations

import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

from .storage.format import WalletFileError

DIR_NAME = "pyChainWallet"
WALLET_NAME = "wallet.dat"
LOGS_NAME = "logs"
TRASH_NAME = "trash"


def system_name() -> str:
    """linux, macos, or windows."""
    if sys.platform.startswith("linux"):
        return "linux"
    if sys.platform == "darwin":
        return "macos"
    if sys.platform in ("win32", "cygwin"):
        return "windows"
    raise RuntimeError(f"unsupported system: {sys.platform}")


def data_dir() -> Path:
    """~/pyChainWallet on Linux and macOS, the user home folder on Windows."""
    system_name()
    return Path.home() / DIR_NAME


def logs_dir() -> Path:
    return data_dir() / LOGS_NAME


def wallet_file() -> Path:
    return data_dir() / WALLET_NAME


def trash_dir(wallet: Path) -> Path:
    """pyChainWallet/trash next to the wallet file."""
    return Path(wallet).parent / TRASH_NAME


def archive_wallet_file(path: Path, when: datetime | None = None) -> Path:
    """Move wallet.dat to trash without reading bytes. Name: wallet_DD.MM.YYYY.dat."""
    source = Path(path)
    if not source.is_file():
        raise WalletFileError("the wallet file cannot be read")
    folder = trash_dir(source)
    folder.mkdir(parents=True, exist_ok=True)
    restrict(folder, 0o700)
    moment = when or datetime.now()
    target = folder / f"wallet_{moment.strftime('%d.%m.%Y')}.dat"
    if target.exists():
        target = folder / f"wallet_{moment.strftime('%d.%m.%Y_%H-%M-%S')}.dat"
        extra = 2
        while target.exists():
            target = folder / f"wallet_{moment.strftime('%d.%m.%Y_%H-%M-%S')}_{extra}.dat"
            extra += 1
    shutil.move(str(source), str(target))
    restrict(target, 0o600)
    return target


def restrict(path: Path, mode: int) -> None:
    """Unix chmod. No-op on Windows."""
    if system_name() == "windows":
        return
    os.chmod(path, mode)


def ensure_data_dir() -> Path:
    """Create pyChainWallet and logs. Does not create wallet.dat."""
    root = data_dir()
    logs = root / LOGS_NAME
    root.mkdir(parents=True, exist_ok=True)
    logs.mkdir(parents=True, exist_ok=True)
    restrict(root, 0o700)
    restrict(logs, 0o700)
    return root
