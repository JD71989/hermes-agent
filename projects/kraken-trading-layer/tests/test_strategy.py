from decimal import Decimal as D

import pytest

from kraken_trading_layer.strategy import ema, market_regime


def test_ema_uses_seed_sma_and_returns_decimal():
    assert ema([D("1"), D("2"), D("3"), D("4")], 3) == D("3")


def test_ema_rejects_insufficient_data():
    with pytest.raises(ValueError):
        ema([D("1")], 2)


def test_regime_needs_enough_data():
    assert market_regime([D("1")] * 10) == "insufficient_data"
