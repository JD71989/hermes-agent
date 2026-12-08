from decimal import Decimal as D

import pytest

from kraken_trading_layer.paper import Side, create_paper_trade


def test_creates_paper_trade_only():
    item = create_paper_trade("XBTUSD", Side.BUY, D("0.01"), D("47000"))
    assert item.side is Side.BUY
    assert item.quantity == D("0.01")


def test_rejects_nonpositive_size():
    with pytest.raises(ValueError):
        create_paper_trade("XBTUSD", Side.BUY, D("0"), D("47000"))
