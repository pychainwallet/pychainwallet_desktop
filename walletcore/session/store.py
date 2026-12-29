"""wallet.dat session. Save requires an open session. Plaintext with phrases is not written to disk."""

from __future__ import annotations

from pathlib import Path

from ..storage.format import (
    Wallet,
    WalletFileError,
    is_legacy_text,
    parse_text,
    serialize,
    write_bytes,
)


class WalletStore:
    """Wallet file. After unlock/create, load and save use session memory."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._session = None
        self._internals: dict = {"wallet_internal": None}
        self._rewrite = False

    @property
    def opened(self) -> bool:
        return self._session is not None

    def attach(self, session) -> None:
        """Attach an open Seal or a test session with the same interface."""
        self._session = session

    def is_legacy(self) -> bool:
        """File is still in the old "name phrase count" form."""
        if self._session is not None or not self.path.exists():
            return False
        return is_legacy_text(self.path.read_text(encoding="utf-8"))

    def take_rewrite(self) -> bool:
        """True once if the file must be rewritten after a read."""
        flag, self._rewrite = self._rewrite, False
        return flag

    def load(self) -> list[Wallet]:
        """Missing file is an empty list."""
        text = self._text()
        if text is None:
            return []
        wallets, internals, rewrite = parse_text(text)
        self._internals = internals
        self._rewrite = rewrite
        return wallets

    def dumps(self, wallets: list[Wallet]) -> str:
        """Plaintext for encryption. Not written to disk."""
        return serialize(wallets, self._internals)

    def save(self, wallets: list[Wallet]) -> None:
        """Rewrite the whole file with the open session's bytes."""
        if self._session is None:
            raise WalletFileError("the wallet is not open")
        previous = self._session.text
        self._session.text = self.dumps(wallets)
        try:
            write_bytes(self.path, self._session.export())
        except WalletFileError:
            # Disk write failed: roll session text back.
            self._session.text = previous
            raise

    def _text(self) -> str | None:
        if self._session is not None:
            return self._session.text
        if not self.path.exists():
            return None
        return self.path.read_text(encoding="utf-8")
