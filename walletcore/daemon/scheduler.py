"""Account sync schedule from first visit. Missed slots are skipped, not caught up."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable

SYNC_EVERY = 10 * 60
HISTORY_EVERY = 15 * 60


async def run_schedule(due: Callable[[bool, bool], None], *,
                       balances_every: Callable[[], float] = lambda: SYNC_EVERY,
                       history_every: Callable[[], float] = lambda: HISTORY_EVERY) -> None:
    """Call due(balances, history) on each slot. Intervals are callables so tests can shrink them."""
    started = time.monotonic()
    next_balance = started + balances_every()
    next_history = started + history_every()
    while True:
        delay = min(next_balance, next_history) - time.monotonic()
        await asyncio.sleep(max(delay, 0))
        now = time.monotonic()
        balances = now >= next_balance
        history = now >= next_history
        if balances:
            next_balance = _next(next_balance, balances_every(), now)
        if history:
            next_history = _next(next_history, history_every(), now)
        due(balances, history)


def _next(previous: float, every: float, now: float) -> float:
    moment = previous + every
    while moment <= now:
        moment += every if every > 0 else 1e-3
    return moment
