"""Window and taskbar icon."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

_LOGO_PATH = Path(__file__).resolve().parent / "assets" / "wallet.png"
_SIZES = (16, 24, 32, 48, 64, 128, 256)
_WINDOWS_APP_ID = "pyChainWallet.Desktop"
_MACOS_DOCK_IMAGE = None
APP_TITLE = "pyChain Wallet"


def logo_path() -> Path:
    """Logo file next to the UI, independent of the current working directory."""
    return _LOGO_PATH


def wallet_icon() -> QIcon:
    icon = QIcon()
    source = QPixmap(str(_LOGO_PATH))
    if source.isNull():
        return icon
    for size in _SIZES:
        icon.addPixmap(
            source.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )
    return icon


def prepare_platform() -> None:
    """Set AppUserModelID so Windows does not use the python.exe icon."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(_WINDOWS_APP_ID)
    except (AttributeError, OSError):
        return


def apply_app_icon(app: QApplication) -> None:
    app.setApplicationName("pyChainWallet")
    app.setApplicationDisplayName(APP_TITLE)
    icon = wallet_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)
    if sys.platform == "darwin":
        _set_macos_dock_icon()


def apply_window_icon(window: QWidget) -> None:
    """Window icon; Linux and Windows taskbars read this."""
    icon = wallet_icon()
    if not icon.isNull():
        window.setWindowIcon(icon)


def _set_macos_dock_icon() -> None:
    """macOS Dock ignores the window icon; set NSApplication icon."""
    global _MACOS_DOCK_IMAGE
    if not _LOGO_PATH.is_file():
        return
    try:
        import ctypes
        import ctypes.util

        appkit = "/System/Library/Frameworks/AppKit.framework/AppKit"
        ctypes.cdll.LoadLibrary(appkit)
        libobjc = ctypes.util.find_library("objc")
        if libobjc is None:
            return
        objc = ctypes.cdll.LoadLibrary(libobjc)
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]

        def send(restype, receiver, selector: bytes, *args):
            prototype = ctypes.CFUNCTYPE(
                restype,
                ctypes.c_void_p,
                ctypes.c_void_p,
                *(ctype for ctype, _value in args),
            )
            call = prototype(ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value)
            return call(receiver, objc.sel_registerName(selector), *(value for _ctype, value in args))

        ns_application = objc.objc_getClass(b"NSApplication")
        ns_image = objc.objc_getClass(b"NSImage")
        ns_string = objc.objc_getClass(b"NSString")
        if not (ns_application and ns_image and ns_string):
            return
        shared = send(ctypes.c_void_p, ns_application, b"sharedApplication")
        path = send(
            ctypes.c_void_p,
            ns_string,
            b"stringWithUTF8String:",
            (ctypes.c_char_p, str(_LOGO_PATH).encode("utf-8")),
        )
        allocated = send(ctypes.c_void_p, ns_image, b"alloc")
        if not (shared and path and allocated):
            return
        image = send(
            ctypes.c_void_p,
            allocated,
            b"initWithContentsOfFile:",
            (ctypes.c_void_p, path),
        )
        if not image:
            return
        # Keep the logo from being treated as a template image.
        send(None, image, b"setTemplate:", (ctypes.c_bool, False))
        send(
            None,
            shared,
            b"setApplicationIconImage:",
            (ctypes.c_void_p, image),
        )
        _MACOS_DOCK_IMAGE = image
    except (AttributeError, OSError, ValueError):
        return
