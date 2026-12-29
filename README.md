# pychainwallet_desktop

Desktop HD wallet for Bitcoin, Ethereum, USDT, TRON, and Monero. One 12-word phrase can hold several accounts. Addresses match MetaMask, Trust Wallet, TronLink, Cake Wallet, and Monero GUI.

The library underneath is [pychainlib](https://pypi.org/project/pychainlib/). The console wallet is [pychainwallet](https://github.com/pychainwallet/pychainwallet).

**Requirements:** Python 3.11, 3.12, or 3.13. Python 3.14 is not supported yet: `coincurve` has no ready-made build for it.

## Check out our [website](https://pychainwallet.com)
there you can download .exe, .deb, .dmg files.


## Screenshots

Password

<img src="screenshots/password.png" alt="Password screen" width="560">

Wallet list

<img src="screenshots/wallet-list.png" alt="Wallet list" width="560">

Account

<img src="screenshots/account.png" alt="Account balances" width="560">

Ethereum

<img src="screenshots/ethereum.png" alt="Ethereum asset" width="560">

Receive

<img src="screenshots/receive.png" alt="Receive Ethereum" width="560">

Monero

<img src="screenshots/monero.png" alt="Monero wallet" width="560">

Monero account

<img src="screenshots/monero-account.png" alt="Monero account" width="560">

## Install from GitHub

The data file stays in `~/pyChainWallet`, so the current directory does not matter.

### Linux and macOS

```bash
git clone https://github.com/pychainwallet/pychainwallet_desktop.git
cd pychainwallet_desktop
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python main.py
```

### Windows

```bash
git clone https://github.com/pychainwallet/pychainwallet_desktop.git
cd pychainwallet_desktop
py -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

## First start

1. The wallet creates `~/pyChainWallet` and `~/pyChainWallet/logs`. On Windows the folder is under the user home directory.
2. There is no `wallet.dat` yet, so the wallet asks for a password twice. After that it writes the encrypted file.
3. In the wallet list, **Create** makes a wallet and **Import** accepts a phrase. Create and import accept 12 words only.
4. Write a new phrase on paper. Without it the coins cannot be recovered.

On later starts the wallet asks only for the password. One `wallet.dat` can be open in one window. The console wallet uses the same file, so the two windows cannot run together. If the wallet is already open, a second start prints `The wallet is already open in another window. Close it and start again.` and exits.

If the password is forgotten, **Forgot password?** does not erase the file. After confirmation the old file moves to `~/pyChainWallet/trash/wallet_DD.MM.YYYY.dat`, and the wallet asks for a password for a new file.

## Screens

| Screen | What it does |
| --- | --- |
| Wallet list | **Open** shows Bitcoin, Ethereum, USDT, and TRON. **Open Monero** shows Monero accounts. **Create** and **Import** add a wallet. The menu on a row can rename or delete it |
| Account | balances, history, chart, add account, add token |
| Coin address | copy address, QR, send, receive |
| Send | **Preview** builds the transaction, **Confirm** signs and broadcasts |
| Monero | **Connect** starts the scan. After sync you can send, receive, create accounts, and export 12-word or 25-word phrases |

The default table shows BTC, ETH, USDT on Ethereum, TRX, and USDT on TRON. Bitcoin is the whole account: receive and change addresses together.

## Send

1. Enter the recipient and the amount. An empty amount sends everything left after the fee.
2. Press **Preview**. The wallet checks the address, then shows where, how much, and the fee. Nothing is signed yet.
3. Press **Confirm** to sign and broadcast.

A token fee is paid in the network coin: Ethereum USDT in ETH, TRC-20 in TRX.

## Files

| Path | What it is |
| --- | --- |
| `~/pyChainWallet/wallet.dat` | phrases, accounts, last balances and history. Encrypted, mode `0600` |
| `~/pyChainWallet/wallet.dat.lock` | one-window lock |
| `~/pyChainWallet/trash/` | previous `wallet.dat` files moved after a forgotten password |
| `~/pyChainWallet/logs/desktop_wallet.log` | desktop log |
| `~/pyChainWallet/logs/monerod.log` | Monero scan log |

`WALLET_LOG=DEV` or `WALLET_LOG=PROD` sets the log mode. `WALLET_LOG_MAX_MB` sets the size limit of one log file.

The backup of the wallet is the phrase on paper, not the file.

Coin logos come from [trustwallet/assets](https://github.com/trustwallet/assets). The Monero logo is stored next to them.

## Support the project

If pychainwallet is useful to you, you can support development with a donation:

| Network | Address |
| --- | --- |
| BTC | `bc1q8fwudalqs0fta434ukemwytkq3r7seskfxzh0e` |
| ETH | `0x26e655CA3B88d313aF3e2b1819F7d69443D4a917` |
| TRX or USDT | `TMghhAPd3CBrd5o2UaDLgHxxN8fWfosfuf` |
| XMR | `8AjoTA6RLHs2Lr8DoPLHxTRXhz4mF4AT54EDPEDDYLEPAb2s56kP5nWXhTAPUF9oMUMj3JVKuBeNERx38rqxnp2MMGHQ1bT` |

## License

MIT. See [LICENSE](LICENSE). Trust Wallet assets keep their own [LICENSE](ui/assets/trustwallet/LICENSE).
