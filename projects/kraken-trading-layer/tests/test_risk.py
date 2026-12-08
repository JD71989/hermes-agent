from decimal import Decimal as D

import pytest

from kraken_trading_layer.risk import assess_trade


def test_risk_size_uses_only_remaining_budget_and_buffer():
    result = assess_trade(starting_balance=D("1000"), current_balance=D("1000"),
                          entry_price=D("50000"), stop_price=D("49000"),
                          risk_fraction=D("0.05"), safety_buffer_fraction=D("0.5"))
    assert result.approved
    assert result.max_loss == D("0.75")
    assert result.quantity == D("0.00075")


def test_rejects_at_loss_floor():
    result = assess_trade(starting_balance=D("1000"), current_balance=D("970"),
                          entry_price=D("50000"), stop_price=D("49000"))
    assert not result.approved
    assert result.quantity == 0


def test_rejects_stop_above_entry_for_long_plan():
    with pytest.raises(ValueError):
        assess_trade(starting_balance=D("1000"), current_balance=D("1000"),
                     entry_price=D("100"), stop_price=D("101"))
