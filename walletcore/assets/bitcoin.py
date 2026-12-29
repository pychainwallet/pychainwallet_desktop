"""Bitcoin handler. Balance and transfer cover both address branches."""

from __future__ import annotations

from pychainlib.chain import BITCOIN

from ..transfer import engine as transfer
from ..account.btc_scan import MAX_INDEX, our_addresses, scan_account, scan_depth
from ..account.history import btc_items
from ..runtime.journal import log_error, log_service
from .base import AssetHandler, Draft, SendForm, SendRequest


class BitcoinAsset(AssetHandler):
    history_tries = 3
    absent_after = 600.0

    def form(self, row) -> SendForm:
        return SendForm(
            "Amount in BTC, from the whole account, not from one address. "
            "Change goes to the next free change address. " + self.enter_hint(),
            "0.0001",
            "recipient address bc1…, 1… or 3…",
        )

    async def balance(self, ctx, row, *, phrase, account_index, epoch) -> int:
        client = ctx.clients.btc
        if not phrase:
            return await client.get_balance(row.address)
        # Phrase derives …/0/i and …/1/i. Only the address is logged.
        scan = await scan_account(phrase, account_index, client)
        ctx.portfolio.remember_btc(row.symbol, row.address, scan, epoch)
        if scan.truncated:
            log_error(f"balances BTC scan hit address {MAX_INDEX}, the total may be incomplete")
        log_service(
            f"balances BTC account {account_index + 1}: "
            f"receive {scan.receive_address}, amount {scan.total_sats} satoshi"
        )
        return scan.total_sats

    async def history(self, ctx, row) -> list[dict]:
        scan = ctx.portfolio.btc_scan(row.symbol, row.address)
        addresses = scan.history_addresses() if scan is not None else [row.address]
        log_service("history BTC " + ", ".join(addresses))
        return await btc_items(ctx.clients.btc, addresses)

    def address_book(self, phrase, accounts, scan=None) -> dict[str, str]:
        return our_addresses(phrase, accounts, scan_depth(scan))

    def address_book_key(self, scan=None) -> int:
        return scan_depth(scan)

    async def preview(self, ctx, request: SendRequest) -> Draft:
        tx, paths, scan = await transfer.preview_btc(
            request.phrase, request.account_number, request.to, request.amount,
            request.row.address, client=ctx.clients.btc,
        )
        ctx.portfolio.remember_btc("BTC", request.row.address, scan, ctx.portfolio.epoch)
        return Draft(tx, paths, transfer.describe_btc(tx))

    async def submit(self, ctx, request, draft: Draft) -> str:
        return await transfer.submit_btc(
            request.phrase, request.account_number, draft.tx, draft.extra, client=ctx.clients.btc,
        )

    def client(self, ctx):
        return ctx.clients.btc

    def tx_url(self, tx_hash: str) -> str:
        return BITCOIN.tx_url(tx_hash)

    async def finish(self, ctx, tx_hash: str) -> tuple[str, bool]:
        return await transfer.finish_btc(tx_hash, client=ctx.clients.btc)
