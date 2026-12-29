"""Network-dot health from HTTP outcomes. Color uses the last WINDOW seconds.

over RED_ABOVE red, YELLOW_AT to RED_ABOVE yellow, below YELLOW_AT green.
Empty window leaves the color. Starts green.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable

import httpx

#: Recolor interval. Tests may replace this before the task starts.
EVERY = 30.0
WINDOW = 15 * 60
#: Yellow from this share, inclusive.
YELLOW_AT = 0.30
#: Red above this share. Exactly 70% is still yellow.
RED_ABOVE = 0.70

#: Statuses that make the library try the next node, plus 403.
_BAD_STATUS = frozenset({403, 408, 425, 429, 500, 502, 503, 504})
_CAPTCHA = (
    "captcha",
    "cf-challenge",
    "hcaptcha",
    "recaptcha",
    "just a moment",
    "attention required",
)

_WORDS = {"green": "green", "yellow": "yellow", "red": "red"}


def bad_response(status: int, body: str) -> bool:
    """True if the response should count as a failure. Captcha text counts even without 403. 400 does not."""
    text = body.lower()
    if any(mark in text for mark in _CAPTCHA):
        return True
    return status in _BAD_STATUS


class Health:
    """Request outcomes for the last 15 minutes and the current dot color."""

    def __init__(self) -> None:
        self.level = "green"
        self.last_bad = 0
        self.last_total = 0
        self._events: list[tuple[float, bool]] = []
        self._listeners: list[Callable[[str], None]] = []

    def note(self, bad: bool, now: float | None = None) -> None:
        """Record one finished request. Color is recomputed by judge."""
        moment = time.monotonic() if now is None else now
        self._events.append((moment, bad))

    def watch(self, listener: Callable[[str], None]) -> None:
        """Listener receives the color after judge."""
        self._listeners.append(listener)

    def unwatch(self, listener: Callable[[str], None]) -> None:
        if listener in self._listeners:
            self._listeners.remove(listener)

    def judge(self, now: float | None = None) -> str:
        """Color from the last WINDOW seconds. Empty window leaves the color."""
        moment = time.monotonic() if now is None else now
        self._events = [(stamp, bad) for stamp, bad in self._events if moment - stamp <= WINDOW]
        window = [bad for _stamp, bad in self._events]
        self.last_total = len(window)
        self.last_bad = sum(1 for bad in window if bad)
        if window:
            ratio = self.last_bad / self.last_total
            if ratio > RED_ABOVE:
                self.level = "red"
            elif ratio >= YELLOW_AT:
                self.level = "yellow"
            else:
                self.level = "green"
        for listener in list(self._listeners):
            listener(self.level)
        return self.level

    def reset(self) -> None:
        """Tests only: a clean green start."""
        self.level = "green"
        self.last_bad = 0
        self.last_total = 0
        self._events.clear()


class NetWatch:
    """Task that recomputes the color every EVERY seconds. stop() cancels it."""

    def __init__(self, health: Health) -> None:
        self.health = health
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        """Second call does not start another task."""
        if self._task is not None and not self._task.done():
            return
        self._task = asyncio.create_task(self._loop(), name="net-watch")

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None

    async def _loop(self) -> None:
        from .journal import log_service

        log_service(f"network check every {int(EVERY)} s")
        while True:
            await asyncio.sleep(EVERY)
            level = self.health.judge()
            if self.health.last_total == 0:
                log_service(f"network {_WORDS[level]}, no requests in {int(WINDOW // 60)} min")
            else:
                log_service(
                    f"network {_WORDS[level]}, bad {self.health.last_bad} of {self.health.last_total} "
                    f"in {int(WINDOW // 60)} min"
                )


def note_transport_error(health: Health, err: BaseException) -> None:
    """Record a drop with no response."""
    if isinstance(err, httpx.HTTPError):
        health.note(True)
