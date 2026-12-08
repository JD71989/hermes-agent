"""Read-only public market data adapter for Kraken Spot."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

KRAKEN_API = "https://api.kraken.com/0/public/OHLC"


class MarketDataError(RuntimeError):
    """Raised when public market data cannot be fetched or parsed safely."""


@dataclass(frozen=True, slots=True)
class Candle:
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    vwap: Decimal
    volume: Decimal
    trades: int


def _decimal(value: object, field: str) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise MarketDataError(f"Invalid {field} value") from exc
    if not parsed.is_finite():
        raise MarketDataError(f"Non-finite {field} value")
    return parsed


def fetch_ohlc(pair: str, interval: int = 60, timeout: float = 10.0) -> list[Candle]:
    """Fetch latest Kraken OHLC candles. Kraken limits this endpoint to 720 bars."""
    if not pair or not pair.replace("/", "").isalnum():
        raise ValueError("pair must contain only alphanumeric symbols and optional slash")
    if interval not in {1, 5, 15, 30, 60, 240, 1440, 10080, 21600}:
        raise ValueError("Unsupported Kraken OHLC interval")
    query = urlencode({"pair": pair.replace("/", ""), "interval": interval})
    request = Request(f"{KRAKEN_API}?{query}", headers={"User-Agent": "KrakenTradingLayer/0.1"})
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise MarketDataError("Kraken public OHLC request failed") from exc

    errors = payload.get("error", [])
    if errors:
        raise MarketDataError("Kraken API returned an error: " + ", ".join(map(str, errors)))
    result = payload.get("result", {})
    key = next((name for name in result if name != "last"), None)
    if key is None or not isinstance(result[key], list):
        raise MarketDataError("Kraken response did not contain OHLC rows")

    candles: list[Candle] = []
    for row in result[key]:
        if not isinstance(row, list) or len(row) < 8:
            raise MarketDataError("Malformed OHLC row")
        candle = Candle(
            timestamp=datetime.fromtimestamp(int(row[0]), tz=timezone.utc),
            open=_decimal(row[1], "open"),
            high=_decimal(row[2], "high"),
            low=_decimal(row[3], "low"),
            close=_decimal(row[4], "close"),
            vwap=_decimal(row[5], "vwap"),
            volume=_decimal(row[6], "volume"),
            trades=int(row[7]),
        )
        if candle.high < max(candle.open, candle.close, candle.low):
            raise MarketDataError("Candle high violates OHLC invariants")
        if candle.low > min(candle.open, candle.close, candle.high):
            raise MarketDataError("Candle low violates OHLC invariants")
        candles.append(candle)
    return candles
