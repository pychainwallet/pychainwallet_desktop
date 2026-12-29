"""AssetHandler: balance, history, send form, preview/submit/finish for one coin."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..context import AppContext
    from ..account.balances import Holding


@dataclass(frozen=True)
class SendForm:
    """Send-form labels."""

    hint: str
    example: str
    to_hint: str


@dataclass(frozen=True)
class SendRequest:
    """Send form input. phrase is not logged."""

    phrase: str
    account_number: int
    row: Holding
    to: str
    amount: str


@dataclass(frozen=True)
class Draft:
    """Unsigned transaction. text is the preview."""

    tx: Any
    extra: Any
    text: str


_ENTER = "Enter builds the transaction. Sending is a separate button."


class AssetHandler:
    lane: str | None = None
    history_batch: str | None = None
    history_tries: int = 2
    #: Seconds after send before a missing transfer is treated as failed.
    absent_after: float = 300.0

    def form(self, row: Holding) -> SendForm:
        raise NotImplementedError

    async def balance(self, ctx: AppContext, row: Holding, *, phrase: str | None,
                      account_index: int, epoch: int) -> int:
        raise NotImplementedError

    async def history(self, ctx: AppContext, row: Holding) -> list[dict]:
        raise NotImplementedError

    def address_book(self, phrase: str, accounts: int, scan=None) -> dict[str, str]:
        """scan is the Bitcoin walk from memory."""
        return {}

    def address_book_key(self, scan=None) -> int:
        """Cache key besides phrase and account count."""
        return 0

    async def preview(self, ctx: AppContext, request: SendRequest) -> Draft:
        raise NotImplementedError

    async def submit(self, ctx: AppContext, request: SendRequest, draft: Draft) -> str:
        raise NotImplementedError

    def tx_url(self, tx_hash: str) -> str:
        raise NotImplementedError

    def client(self, ctx: AppContext):
        """ChainClient for this coin."""
        raise NotImplementedError

    async def finish(self, ctx: AppContext, tx_hash: str) -> tuple[str, bool]:
        raise NotImplementedError

    @staticmethod
    def enter_hint() -> str:
        return _ENTER
