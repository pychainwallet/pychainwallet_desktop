"""Transfer: parse amount, preview, sign, send, wait for a block. Phrase and keys are not logged."""

from __future__ import annotations

import re
from decimal import Decimal

from pychainlib import CryptoCore, CryptoLibError, EncodingError, InsufficientFundsError, is_valid_address
from pychainlib.chain import (
    BITCOIN, ETHEREUM, TRON, EsploraClient, EvmChain, EvmClient, TronClient, build_account_transfer,
)
from pychainlib.tx import (
    AmountError,
    EvmTransaction,
    SignedBitcoinTransaction,
    address_to_script,
    from_base_units,
    to_base_units,
)

from ..account.btc_scan import scan_account
from ..runtime.journal import log_error, log_service


class TransferError(Exception):
    """Form cannot be built."""


#: Digits and at most one separator. Rejects "1e3" and "1 000".
_AMOUNT = re.compile(r"\d*[.,]?\d*")

#: Preview warning if fee exceeds this share of the amount.
FEE_SHARE_WARNING = 0.2
#: Gas price warning threshold, wei per gas.
GAS_PRICE_WARNING = 300 * 10**9
#: TRON fee warning, sun.
TRON_FEE_WARNING = 100 * 10**6


def fee_warning(fee: int, amount: int) -> str | None:
    """Warning line if the fee is more than FEE_SHARE_WARNING of the amount."""
    if amount > 0 and fee > amount * FEE_SHARE_WARNING:
        return (f"WARNING: the fee is {fee * 100 // amount}% of the amount — suspiciously high. "
                "Check before you confirm.")
    return None


def _with_warnings(text: str, *warnings: str | None) -> str:
    lines = [line for line in warnings if line]
    return "\n".join([text, *lines]) if lines else text


def eth_wei(text: str) -> int:
    """"0.001" or "0,001" → wei."""
    return units(text, ETHEREUM.decimals, "ETH")


def usdt_units(text: str) -> int:
    """"1.5" or "1,5" → USDT smallest units (6 decimals)."""
    return units(text, ETHEREUM.token("USDT").decimals, "USDT")


def trx_sun(text: str) -> int:
    """"1.5" or "1,5" → sun."""
    return units(text, TRON.decimals, "TRX")


def btc_sats(text: str) -> int:
    """"0.0001" or "0,0001" → satoshi."""
    return units(text, 8, "BTC")


def units(text: str, decimals: int, ticker: str) -> int:
    raw = text.strip()
    if not raw:
        raise TransferError(f"enter an amount in {ticker}")
    if not plain_amount(raw):
        raise TransferError(f"amount must be digits with a dot or comma, for example 0.5 {ticker}")
    raw = raw.replace(",", ".")
    try:
        amount = to_base_units(raw, decimals)
    except AmountError as err:
        raise TransferError(str(err)) from err
    if amount == 0:
        raise TransferError("amount must be greater than zero")
    return amount


def plain_amount(text: str) -> bool:
    """Digits and at most one separator."""
    return bool(_AMOUNT.fullmatch(text)) and any(char.isdigit() for char in text)


def blank(text: str) -> bool:
    """Empty amount means sweep after fee."""
    return not text.strip()


def sender_account(phrase: str, network: str, account_number: int, expect_address: str):
    """account_number is 1-based. Address must match the open row."""
    account = CryptoCore.from_mnemonic(phrase).account(network, account_number - 1)
    if account.address.lower() != expect_address.lower():
        raise TransferError("sender address does not match the open row")
    return account


def describe_eth(tx: EvmTransaction, chain: EvmChain = ETHEREUM) -> str:
    """Native-coin preview text."""
    return _with_warnings(_describe(
        tx, chain,
        where=tx.to,
        amount=_coin(tx.value, chain),
        debit=f"From balance at most:  {_coin(tx.max_total_cost, chain)}",
    ), fee_warning(tx.max_fee, tx.value), _gas_warning(tx))


def describe_token(tx: EvmTransaction, to: str, amount: int, symbol: str, decimals: int,
                   chain: EvmChain = ETHEREUM) -> str:
    """Token preview. To is the recipient, not the contract."""
    return _with_warnings(_describe(
        tx, chain,
        where=to.strip(),
        amount=_amount(amount, decimals) + f" {symbol}",
        debit="\n".join([
            f"Contract:             {tx.to}",
            f"The fee is paid in {chain.symbol}, not in {symbol}.",
            f"From {chain.symbol} balance at most: {_coin(tx.max_fee, chain)}",
        ]),
    ), _gas_warning(tx))


def _gas_warning(tx: EvmTransaction) -> str | None:
    if tx.max_fee_per_gas > GAS_PRICE_WARNING:
        return (f"WARNING: gas price up to {_gwei(tx.max_fee_per_gas)} — suspiciously high. "
                "Check before you confirm.")
    return None


def describe_usdt(tx: EvmTransaction, to: str, amount: int) -> str:
    """USDT preview on Ethereum."""
    return describe_token(tx, to, amount, "USDT", ETHEREUM.token("USDT").decimals)


def _describe(tx: EvmTransaction, chain: EvmChain, where: str, amount: str, debit: str) -> str:
    return "\n".join([
        f"To:                   {where}",
        f"Amount:               {amount}",
        f"Nonce:                {tx.nonce}",
        f"Gas:                  {tx.gas_limit}",
        f"Tip:                  {_gwei(tx.max_priority_fee_per_gas)}",
        f"Max fee:              {_gwei(tx.max_fee_per_gas)}",
        f"Fee at most:          {_coin(tx.max_fee, chain)}",
        debit,
    ])


def evm_destination(text: str, network: str = "ethereum") -> str:
    """Validated EVM address."""
    destination = text.strip()
    if not destination:
        raise TransferError("Enter the recipient address")
    if not is_valid_address(network, destination):
        raise TransferError("Invalid address format")
    return destination


async def preview_eth(sender: str, to: str, amount_text: str, *, client: EvmClient) -> EvmTransaction:
    """Unsigned native transfer. Network supplies nonce, gas, balance."""
    destination = evm_destination(to, client.chain.name)
    chain = client.chain
    if blank(amount_text):
        log_service(f"transfer.preview {chain.symbol} max {sender} → {destination}")
        tx = await client.build_native_transfer(sender, destination, 0, sweep=True)
    else:
        wei = units(amount_text, chain.decimals, chain.symbol)
        log_service(f"transfer.preview {chain.symbol} {_coin(wei, chain)} {sender} → {destination}")
        tx = await client.build_native_transfer(sender, destination, wei)
    _log_evm(tx, chain)
    return tx


async def preview_token(sender: str, contract: str, decimals: int, symbol: str, to: str,
                        amount_text: str, *, client: EvmClient) -> tuple[EvmTransaction, int]:
    """Unsigned ERC-20 transfer."""
    destination = evm_destination(to, client.chain.name)
    if blank(amount_text):
        amount = await client.token_balance(contract, sender)
        if amount <= 0:
            raise TransferError(f"no {symbol} on the balance")
        log_service(f"transfer.preview {symbol} max {_amount(amount, decimals)} {sender} → {destination}")
    else:
        amount = units(amount_text, decimals, symbol)
        log_service(f"transfer.preview {symbol} {_amount(amount, decimals)} {sender} → {destination}")
    tx = await client.build_token_transfer(sender, contract, destination, amount)
    _log_evm(tx, client.chain)
    return tx, amount


async def submit_evm(account, tx: EvmTransaction, what: str, *, client: EvmClient) -> str:
    """Sign and broadcast. finish_evm waits for the receipt."""
    signed = tx.sign(account.private_key)
    if signed.recover_sender().lower() != account.address.lower():
        raise TransferError("the signature sender does not match the row address")
    log_service(f"transfer send {what} nonce {tx.nonce}")
    try:
        tx_hash = await client.broadcast(signed)
    except CryptoLibError as err:
        log_error(f"transfer send failed: {err}")
        raise
    log_service(f"transfer sent {tx_hash} {client.chain.tx_url(tx_hash)}")
    return tx_hash


async def finish_evm(tx_hash: str, *, client: EvmClient) -> tuple[str, bool]:
    """Wait for receipt. Second value is True on revert."""
    try:
        receipt = await client.wait_for_confirmation(tx_hash)
    except CryptoLibError as err:
        log_error(f"transfer receipt did not arrive: {err}")
        raise
    status = "success" if receipt.success else "reverted"
    fee = _coin(receipt.fee, client.chain)
    log_service(
        "transfer receipt %s block %s gas %s fee %s"
        % (status, receipt.block_number, receipt.gas_used, fee)
    )
    text = "\n".join([
        status,
        client.chain.tx_url(tx_hash),
        f"Block:     {receipt.block_number}",
        f"Gas:       {receipt.gas_used}",
        f"Fee:       {fee}",
    ])
    return text, not receipt.success


def _log_evm(tx: EvmTransaction, chain: EvmChain) -> None:
    log_service(
        "transfer.preview ready nonce %s gas %s fee up to %s"
        % (tx.nonce, tx.gas_limit, _coin(tx.max_fee, chain))
    )


def tron_destination(text: str) -> str:
    destination = text.strip()
    if not destination:
        raise TransferError("Enter the recipient address")
    if not is_valid_address("tron", destination):
        raise TransferError("Invalid address format")
    return destination


def describe_trx(tx) -> str:
    """TRX preview. No key."""
    lines = [
        f"To:         {tx.to}",
        f"Amount:     {_trx(tx.amount)}",
        f"Fee:        {_trx(tx.fee_sun)}",
    ]
    if tx.activation_fee_sun:
        lines.append("The recipient is not activated yet. The fee includes 1 TRX.")
    return _with_warnings("\n".join(lines), fee_warning(tx.fee_sun - tx.activation_fee_sun, tx.amount))


def describe_tron_token(tx, to: str, amount: int, symbol: str, decimals: int) -> str:
    """TRC-20 preview. Fee is in TRX; cap may exceed the estimate."""
    return "\n".join([
        f"To:         {to.strip()}",
        f"Amount:     {_amount(amount, decimals)} {symbol}",
        f"Contract:   {tx.to}",
        f"Fee:        {_trx(tx.fee_sun)}",
        f"Cap:        {_trx(tx.fee_limit)}",
        "The fee is paid in TRX.",
    ]) + ("\nWARNING: the fee is more than 100 TRX — suspiciously high. Check before you confirm."
          if tx.fee_sun > TRON_FEE_WARNING else "")


async def preview_trx(sender: str, to: str, amount_text: str, *, client: TronClient):
    """Unsigned TRX transfer."""
    destination = tron_destination(to)
    if blank(amount_text):
        log_service(f"transfer.preview TRX max {sender} → {destination}")
        tx = await client.build_native_transfer(sender, destination, 0, sweep=True)
    else:
        sun = trx_sun(amount_text)
        log_service(f"transfer.preview TRX {_trx(sun)} {sender} → {destination}")
        tx = await client.build_native_transfer(sender, destination, sun)
    log_service(f"transfer.preview ready fee {_trx(tx.fee_sun)}")
    return tx


async def preview_tron_token(sender: str, contract: str, decimals: int, symbol: str,
                             to: str, amount_text: str, *, client: TronClient):
    """Unsigned TRC-20 transfer."""
    destination = tron_destination(to)
    if blank(amount_text):
        amount = await client.token_balance(contract, sender)
        if amount <= 0:
            raise TransferError(f"no {symbol} on the balance")
        log_service(f"transfer.preview {symbol} max {_amount(amount, decimals)} {sender} → {destination}")
    else:
        amount = units(amount_text, decimals, symbol)
        log_service(f"transfer.preview {symbol} {_amount(amount, decimals)} {sender} → {destination}")
    tx = await client.build_token_transfer(sender, contract, destination, amount)
    log_service(f"transfer.preview ready fee {_trx(tx.fee_sun)} cap {_trx(tx.fee_limit)}")
    return tx, amount


async def submit_trx(account, tx, *, client: TronClient) -> str:
    """Sign and broadcast TRX or TRC-20."""
    signed = tx.sign(account.private_key)
    log_service(f"transfer send TRON {tx.amount} → {tx.to}")
    return await client.broadcast(signed)


async def finish_trx(tx_hash: str, *, client: TronClient) -> tuple[str, bool]:
    """Wait for TRON receipt. Second value is True on failure."""
    try:
        receipt = await client.wait_for_confirmation(tx_hash)
    except CryptoLibError as err:
        log_error(f"transfer receipt did not arrive: {err}")
        raise
    status = "success" if receipt.success else "failed"
    log_service(f"transfer receipt {status} block {receipt.block_number}")
    text = "\n".join([
        status,
        TRON.tx_url(tx_hash),
        f"Block:     {receipt.block_number}",
        f"Fee:       {_trx(receipt.fee)}",
    ])
    return text, not receipt.success


def btc_destination(text: str) -> str:
    """Validated Bitcoin address."""
    destination = text.strip()
    if not destination:
        raise TransferError("Enter the recipient address")
    try:
        address_to_script(destination)
    except EncodingError:
        raise TransferError("Invalid address format") from None
    return destination


def describe_btc(tx) -> str:
    """Bitcoin preview. No keys."""
    payment = tx.outputs[0]
    lines = [
        f"To:                   {payment.address}",
        f"Amount:               {_btc(payment.value)}",
        f"Inputs:               {len(tx.inputs)}",
        f"Fee:                  {_btc(tx.fee)}",
    ]
    if len(tx.outputs) > 1:
        change = tx.outputs[1]
        lines.append(f"Change:               {_btc(change.value)}")
        lines.append(f"Change address:       {change.address}")
    else:
        lines.append("No change. The remainder is below dust and goes to the fee.")
    return _with_warnings("\n".join(lines), fee_warning(tx.fee, payment.value))


async def preview_btc(phrase: str, account_number: int, to: str, amount_text: str,
                      expect_address: str, *, client: EsploraClient | None = None):
    """Unsigned BTC transfer from confirmed account coins. Returns tx, input paths, scan. Phrase is not logged."""
    destination = btc_destination(to)
    is_max = blank(amount_text)
    sats = 0 if is_max else btc_sats(amount_text)
    account_index = account_number - 1
    core = CryptoCore.from_mnemonic(phrase)
    if core.account("btc", account_index, index=0).address != expect_address:
        raise TransferError("sender address does not match the open row")
    if client is None:
        raise TransferError("no Bitcoin client")
    log_service(f"transfer.preview BTC {'max' if is_max else _btc(sats)} → {destination}")
    scan = await scan_account(phrase, account_index, client)
    try:
        draft = await build_account_transfer(
            client, core, account_index, destination, None if is_max else sats, scan=scan,
        )
    except InsufficientFundsError as err:
        raise TransferError(str(err)) from None
    tx = draft.unsigned
    log_service(
        "transfer.preview ready inputs %s fee %s change %s"
        % (len(tx.inputs), _btc(tx.fee), draft.change_address)
    )
    return tx, draft.inputs_paths, scan


def sign_btc_transaction(phrase: str, account_index: int, tx, paths) -> SignedBitcoinTransaction:
    """Sign each input with that address's key."""
    if len(paths) != len(tx.inputs):
        raise TransferError("input paths do not match the built transaction")
    core = CryptoCore.from_mnemonic(phrase)
    keys = [
        core.account("btc", account_index, index=address_index, change=change).private_key
        for change, address_index in paths
    ]
    signed = tx.sign_inputs(keys)
    if not signed.verify():
        raise TransferError("the signature failed self-check")
    return signed


async def submit_btc(phrase: str, account_number: int, tx, paths, *, client: EsploraClient) -> str:
    """Sign and broadcast BTC."""
    signed = sign_btc_transaction(phrase, account_number - 1, tx, paths)
    payment = tx.outputs[0]
    log_service(f"transfer send BTC {_btc(payment.value)} → {payment.address} fee {_btc(tx.fee)}")
    try:
        txid = await client.broadcast(signed)
    except CryptoLibError as err:
        log_error(f"transfer send failed: {err}")
        raise
    log_service(f"transfer sent {txid} {BITCOIN.tx_url(txid)}")
    return txid


async def finish_btc(txid: str, *, client: EsploraClient) -> tuple[str, bool]:
    """Wait for the first block. Second value is always False."""
    try:
        height = (await client.wait_for_confirmation(txid)).block_number
    except CryptoLibError as err:
        log_error(f"transfer receipt did not arrive: {err}")
        raise
    log_service(f"transfer receipt success block {height}")
    return "\n".join(["success", BITCOIN.tx_url(txid), f"Block:     {height}"]), False


def pending_text(url: str) -> str:
    """Text while waiting for the first block."""
    return "Sent, waiting for the first block\n" + url


def amount_text(amount: int, decimals: int) -> str:
    """Smallest units → string without trailing zeros."""
    return _amount(amount, decimals)


def _amount(amount: int, decimals: int) -> str:
    text = format(from_base_units(amount, decimals), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _trx(sun: int) -> str:
    return _amount(sun, TRON.decimals) + " TRX"


def _btc(sats: int) -> str:
    return _amount(sats, 8) + " BTC"


def _coin(wei: int, chain: EvmChain = ETHEREUM) -> str:
    return _amount(wei, chain.decimals) + f" {chain.symbol}"


def _gwei(wei: int) -> str:
    value = Decimal(wei) / Decimal(10**9)
    return f"{value:.4f} gwei"
