"""In-memory paper-trade journal primitives. No exchange connectivity or order placement."""

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum


class Side(str, Enum):
    BUY = "buy"
    SELL = "sell"


@dataclass(frozen=True, slots=True)
class PaperTrade:
    symbol: str
    side: Side
    quantity: Decimal
    reference_price: Decimal
    created_at: datetime
    note: str = ""


def create_paper_trade(symbol: str, side: Side, quantity: Decimal, reference_price: Decimal,
                       note: str = "") -> PaperTrade:
    if not symbol or not symbol.isalnum():
        raise ValueError("symbol must be alphanumeric, for example XBTUSD")
    if quantity <= 0 or reference_price <= 0:
        raise ValueError("quantity and reference_price must be positive")
    if not quantity.is_finite() or not reference_price.is_finite():
        raise ValueError("quantity and reference_price must be finite")
    return PaperTrade(symbol, side, quantity, reference_price, datetime.now(timezone.utc), note)
