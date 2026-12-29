"""Send-window status in memory. generation drops late answers."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class TransferStatus:
    """Last window text. failed draws in red."""

    generation: int
    text: str
    failed: bool
    ready: bool = False


class TransferBoard:
    """Status map. Key is wallet id, account, coin."""

    def __init__(self) -> None:
        self._items: dict[tuple, TransferStatus] = {}
        self._listeners: list = []

    def begin(self, key: tuple) -> int:
        """Bump generation. Returns the new number."""
        current = self._items.get(key)
        generation = 1 if current is None else current.generation + 1
        text = "" if current is None else current.text
        failed = False if current is None else current.failed
        self._items[key] = TransferStatus(generation, text, failed, False)
        return generation

    def put(self, key: tuple, generation: int, text: str, failed: bool = False,
            ready: bool = False) -> bool:
        """Write if generation is current. Returns False if stale."""
        current = self._items.get(key)
        if current is None or current.generation != generation:
            return False
        current.text = text
        current.failed = failed
        current.ready = ready
        for listener in list(self._listeners):
            listener(key, current)
        return True

    def generation(self, key: tuple) -> int:
        current = self._items.get(key)
        return 0 if current is None else current.generation

    def get(self, key: tuple) -> TransferStatus | None:
        current = self._items.get(key)
        if current is None or not current.text:
            return None
        return current

    def watch(self, listener) -> None:
        self._listeners.append(listener)

    def unwatch(self, listener) -> None:
        self._listeners = [item for item in self._listeners if item is not listener]

    def clear(self) -> None:
        """Tests only: clear texts, keep listeners."""
        self._items.clear()
