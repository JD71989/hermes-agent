"""Small deterministic indicator functions for research; not trade recommendations."""

from decimal import Decimal
from typing import Sequence


def ema(values: Sequence[Decimal], period: int) -> Decimal:
    if period < 1:
        raise ValueError("period must be >= 1")
    if len(values) < period:
        raise ValueError("not enough observations for EMA")
    if any(not value.is_finite() for value in values):
        raise ValueError("values must be finite")
    alpha = Decimal("2") / Decimal(period + 1)
    current = sum(values[:period], Decimal("0")) / Decimal(period)
    for value in values[period:]:
        current = alpha * value + (Decimal("1") - alpha) * current
    return current


def market_regime(closes: Sequence[Decimal]) -> str:
    """Classify a basic long-term regime; deliberately returns neutral on weak data."""
    if len(closes) < 50:
        return "insufficient_data"
    fast = ema(closes[-20:], 10)
    slow = ema(closes[-50:], 30)
    latest = closes[-1]
    if latest > fast > slow:
        return "uptrend"
    if latest < fast < slow:
        return "downtrend"
    return "mixed"
