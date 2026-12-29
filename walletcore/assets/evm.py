"""EVM native coins and ERC-20. Fee is in the network coin."""

from __future__ import annotations

from pychainlib.chain import ETHEREUM, EvmChain, Token

from ..transfer import engine as transfer
from ..account.history import eth_item, our_eth_addresses
from ..runtime.journal import log_service
from .base import AssetHandler, Draft, SendForm, SendRequest


class EvmNativeAsset(AssetHandler):
    """Native EVM coin. chain selects chainId and RPC."""

    def __init__(self, chain: EvmChain = ETHEREUM) -> None:
        self.chain = chain

    def form(self, row) -> SendForm:
        return SendForm(
            f"From {row.address}. Amount in {self.chain.symbol}, not in dollars. " + self.enter_hint(),
            "0.001",
            "recipient address 0x…",
        )

    async def balance(self, ctx, row, *, phrase, account_index, epoch) -> int:
        return await ctx.clients.evm(self.chain).get_balance(row.address)

    async def history(self, ctx, row) -> list[dict]:
        log_service(f"history {self.chain.symbol} {row.address}")
        txs = await ctx.clients.evm(self.chain).get_transactions(row.address)
        return [eth_item(tx) for tx in txs]

    def address_book(self, phrase, accounts, scan=None) -> dict[str, str]:
        return our_eth_addresses(phrase, accounts)

    async def preview(self, ctx, request: SendRequest) -> Draft:
        tx = await transfer.preview_eth(
            request.row.address, request.to, request.amount, client=ctx.clients.evm(self.chain),
        )
        return Draft(tx, None, transfer.describe_eth(tx, self.chain))

    async def submit(self, ctx, request, draft: Draft) -> str:
        account = transfer.sender_account(
            request.phrase, self.chain.name, request.account_number, request.row.address)
        what = f"{self.chain.symbol} {draft.tx.value} wei → {draft.tx.to}"
        return await transfer.submit_evm(account, draft.tx, what, client=ctx.clients.evm(self.chain))

    def client(self, ctx):
        return ctx.clients.evm(self.chain)

    def tx_url(self, tx_hash: str) -> str:
        return self.chain.tx_url(tx_hash)

    async def finish(self, ctx, tx_hash: str) -> tuple[str, bool]:
        return await transfer.finish_evm(tx_hash, client=ctx.clients.evm(self.chain))


class Erc20Asset(EvmNativeAsset):
    history_batch = "erc20"

    def contract(self, row) -> str:
        return row.contract or self.chain.token(row.symbol).address

    def form(self, row) -> SendForm:
        return SendForm(
            f"From {row.address}. Amount in {row.symbol}. The fee is paid in {self.chain.symbol}. "
            + self.enter_hint(),
            "1.5",
            "recipient address 0x…",
        )

    async def balance(self, ctx, row, *, phrase, account_index, epoch) -> int:
        return await ctx.clients.evm(self.chain).token_balance(self.contract(row), row.address)

    async def history(self, ctx, row) -> list[dict]:
        token = Token(row.symbol, self.contract(row), row.decimals)
        txs = await ctx.clients.evm(self.chain).get_token_transactions(token, row.address)
        return [eth_item(tx) for tx in txs]

    async def preview(self, ctx, request: SendRequest) -> Draft:
        row = request.row
        tx, amount = await transfer.preview_token(
            row.address, self.contract(row), row.decimals, row.symbol, request.to, request.amount,
            client=ctx.clients.evm(self.chain),
        )
        text = transfer.describe_token(tx, request.to, amount, row.symbol, row.decimals, self.chain)
        return Draft(tx, amount, text)

    async def submit(self, ctx, request, draft: Draft) -> str:
        row = request.row
        account = transfer.sender_account(request.phrase, self.chain.name, request.account_number, row.address)
        what = f"{row.symbol} {transfer.amount_text(draft.extra or 0, row.decimals)} → {request.to.strip()}"
        return await transfer.submit_evm(account, draft.tx, what, client=ctx.clients.evm(self.chain))
