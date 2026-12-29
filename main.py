"""Qt wallet entry point."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import qasync
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

from ui.clipboard import copy_text
from ui.fonts import UI_FAMILY, load_fonts
from ui.icon import apply_app_icon, prepare_platform
from ui.style import STYLESHEET
from ui.window import WalletWindow
from walletcore.api import WalletCore
from walletcore.context import AppContext
from walletcore.paths import ensure_data_dir, logs_dir, system_name, wallet_file
from walletcore.runtime import journal
from walletcore.runtime.journal import log_error, log_screen, setup_business_log, trim_logs
from walletcore.single import AlreadyOpen, InstanceLock


def wallet_path() -> Path:
    system_name()
    ensure_data_dir()
    return wallet_file()


def main() -> None:
    """Exit if this wallet.dat is already open."""
    system_name()
    ensure_data_dir()
    journal._LOG_DIR = logs_dir()
    trim_logs(journal._LOG_DIR)
    path = wallet_file()
    try:
        lock = InstanceLock(path)
        lock.acquire()
    except AlreadyOpen as err:
        print(err, file=sys.stderr)
        raise SystemExit(1) from None

    prepare_platform()
    app = QApplication(sys.argv)
    # Keep the loop alive until the daemon stops.
    app.setQuitOnLastWindowClosed(False)
    apply_app_icon(app)
    load_fonts()
    ui_font = QFont(UI_FAMILY)
    ui_font.setPixelSize(14)
    app.setFont(ui_font)
    app.setStyleSheet(STYLESHEET)

    palette = app.palette()
    palette.setColor(QPalette.PlaceholderText, QColor("#6e7684"))
    app.setPalette(palette)

    setup_business_log(name="desktop_wallet.log")
    core = WalletCore(path, context=AppContext(copy_text=copy_text))

    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)
    closed = asyncio.Event()
    loop.set_exception_handler(_loop_exception)
    sys.excepthook = _ui_exception

    window = WalletWindow(core)
    window._on_closed = closed.set
    window.show()
    screen = app.primaryScreen().availableGeometry()
    window.move(
        screen.x() + (screen.width() - window.width()) // 2,
        screen.y() + (screen.height() - window.height()) // 2,
    )

    def on_quit() -> None:
        closed.set()

    app.aboutToQuit.connect(on_quit)
    log_screen("\n\n\n\nWalletWindow", f"start, file {path.name}")

    async def run() -> None:
        core.start()
        await closed.wait()
        try:
            await core.stop()
            log_screen("WalletWindow", "exit: daemon stopped, clients closed")
        except Exception as err:
            log_error(f"exit: daemon did not stop, {type(err).__name__}: {err}")

    try:
        with loop:
            loop.run_until_complete(run())
    except Exception as err:
        log_error(f"window stopped with error {type(err).__name__}: {err}")
    finally:
        lock.release()


def _ui_exception(exc_type, exc, tb) -> None:
    """Log a Qt handler failure without exiting."""
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc, tb)
        return
    log_error(f"window: {exc_type.__name__}: {exc}")


def _loop_exception(loop, context) -> None:
    """Log a background task failure; ignore CancelledError on exit."""
    err = context.get("exception")
    if isinstance(err, asyncio.CancelledError):
        return
    message = context.get("message", "asyncio")
    if err is None:
        log_error(f"loop: {message}")
        return
    log_error(f"loop: {message}: {type(err).__name__}: {err}")


if __name__ == "__main__":
    import multiprocessing

    # Windows spawn re-runs this file in scan workers. Frozen exe needs this first.
    multiprocessing.freeze_support()
    main()
