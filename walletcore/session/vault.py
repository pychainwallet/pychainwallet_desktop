"""Open or create wallet.dat. After success the store holds the Seal session."""

from __future__ import annotations

from pychainlib.crypto.seal import Seal

from ..runtime.journal import log_service
from ..storage.format import WalletFileError, write_bytes
from .store import WalletStore


def create_file(store: WalletStore, password: str) -> None:
    """New wallet.dat. Creates the parent folder if missing."""
    store.path.parent.mkdir(parents=True, exist_ok=True)
    seal = Seal.create(password, store.dumps([]))
    write_bytes(store.path, seal.export())
    store.attach(seal)
    log_service(f"vault.create_file() created {store.path.name}")


def open_file(store: WalletStore, secret: str) -> None:
    """Password or recovery key. Wrong secret leaves the file unchanged."""
    try:
        blob = store.path.read_bytes()
    except OSError as err:
        raise WalletFileError("the wallet file cannot be read") from err
    seal = Seal.open(blob, secret)
    store.attach(seal)
    log_service(f"vault.open_file() opened {store.path.name}")
