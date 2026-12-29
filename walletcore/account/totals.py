"""Account USD total from known amounts. Not written to the file."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

PENDING = "..."
_SKIP = frozenset({"", "...", "n/a", "network error"})


def format_usd_total(total: Decimal | None) -> str:
    """Decimal → "12.34 $". None → "..."."""
    if total is None:
        return PENDING
    return f"{total.quantize(Decimal('0.01'))} $"


def sum_usd_values(values) -> Decimal | None:
    """Sum USD strings. Empty and n/a are skipped, not zero."""
    total = Decimal("0")
    known = 0
    for raw in values:
        amount = parse_usd(raw)
        if amount is None:
            continue
        total += amount
        known += 1
    if known == 0:
        return None
    return total


def parse_usd(raw) -> Decimal | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if text.endswith("$"):
        text = text[:-1].strip()
    if text in _SKIP:
        return None
    try:
        return Decimal(text)
    except (InvalidOperation, ValueError):
        return None


def total_from_assets(assets) -> str:
    """Snapshot total. assets are AccountSnapshot.assets values."""
    return format_usd_total(sum_usd_values(getattr(asset, "usd", None) for asset in assets))


def total_from_record(record) -> str:
    """Total from file-cache balances."""
    values = []
    for saved in (record.balances or {}).values():
        if isinstance(saved, dict):
            values.append(saved.get("usd"))
    return format_usd_total(sum_usd_values(values))
