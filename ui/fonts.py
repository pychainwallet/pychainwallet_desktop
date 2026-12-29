"""UI and address fonts."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QFontDatabase

_DIR = Path(__file__).resolve().parent / "assets" / "fonts"

UI_FAMILY = "Plus Jakarta Sans"
MONO_FAMILY = "Source Code Pro"


def load_fonts() -> None:
    """Register bundled fonts. Call after QApplication exists."""
    for path in sorted(_DIR.glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(path))
