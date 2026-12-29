"""Named request lanes with a pause. TRON uses one lane because TronGrid 429s without a key."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from ..runtime.journal import log_service


class Lanes:
    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}

    @asynccontextmanager
    async def slot(self, lane: str | None, gap: float = 0):
        """Lane slot. gap <= 0 or lane=None skips the queue."""
        if lane is None or gap <= 0:
            yield
            return
        lock = self._locks.setdefault(lane, asyncio.Lock())
        await lock.acquire()
        try:
            yield
        finally:
            try:
                log_service(f"daemon pause {lane} {gap:g} s")
                await asyncio.sleep(gap)
            finally:
                lock.release()
