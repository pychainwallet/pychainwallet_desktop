"""Clipboard. Qt owns the text while the window is open."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication


def copy_text(text: str) -> bool:
    clipboard = QApplication.clipboard()
    if clipboard is None:
        return False
    clipboard.setText(text)
    return clipboard.text() == text
