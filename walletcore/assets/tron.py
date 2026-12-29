"""TRON: TRX and TRC-20. Requests use the "tron" lane."""

from __future__ import annotations

from pychainlib.chain import TRON

from ..transfer import engine as transfer
from ..account.history import our_tron_addresses, tron_token_item, trx_item
from ..runtime.journal import log_service
from .base import AssetHandler, Draft, SendForm, SendRequest


class TrxAsset(AssetHandler):
    lane = "tron"
    # After tx_lifetime the transfer cannot enter a block.
    absent_after = TRON.tx_lifetime_ms / 1000 + 60

    def form(self, row) -> SendForm:
        return SendForm(
            f"From {row.address}. Amount in TRX. "
            "If the recipient is not activated yet, 1 TRX is added to the fee. " + self.enter_hint(),
            "1.5",
            "recipient address T…",
        )

    async def balance(self, ctx, row, *, phrase, account_index, epoch) -> int:
        return await ctx.clients.tron.get_balance(row.address)

    async def history(self, ctx, row) -> list[dict]:
        log_service(f"history TRX {row.address}")
        return [trx_item(tx) for tx in await ctx.clients.tron.get_transactions(row.address)]

    def address_book(self, phrase, accounts, scan=None) -> dict[str, str]:
        return our_tron_addresses(phrase, accounts)

    async def preview(self, ctx, request: SendRequest) -> Draft:
        tx = await transfer.preview_trx(request.row.address, request.to, request.amount,
                                        client=ctx.clients.tron)
        return Draft(tx, None, transfer.describe_trx(tx))

    async def submit(self, ctx, request, draft: Draft) -> str:
        account = transfer.sender_account(request.phrase, "tron", request.account_number, request.row.address)
        return await transfer.submit_trx(account, draft.tx, client=ctx.clients.tron)

    def client(self, ctx):
        return ctx.clients.tron

    def tx_url(self, tx_hash: str) -> str:
        return TRON.tx_url(tx_hash)

    async def finish(self, ctx, tx_hash: str) -> tuple[str, bool]:
        return await transfer.finish_trx(tx_hash, client=ctx.clients.tron)


class Trc20Asset(TrxAsset):
    history_batch = "trc20"

    def form(self, row) -> SendForm:
        return SendForm(
            f"From {row.address}. Amount in {row.symbol}. The fee is paid in TRX. " + self.enter_hint(),
            "1.5",
            "recipient address T…",
        )

    async def balance(self, ctx, row, *, phrase, account_index, epoch) -> int:
        return await ctx.clients.tron.token_balance(row.contract, row.address)

    async def history(self, ctx, row) -> list[dict]:
        txs = await ctx.clients.tron.get_token_transactions(row.contract, row.address)
        return [tron_token_item(tx) for tx in txs]

    async def preview(self, ctx, request: SendRequest) -> Draft:
        row = request.row
        tx, amount = await transfer.preview_tron_token(
            row.address, row.contract, row.decimals, row.symbol, request.to, request.amount,
            client=ctx.clients.tron,
        )
        return Draft(tx, amount, transfer.describe_tron_token(tx, request.to, amount, row.symbol, row.decimals))
