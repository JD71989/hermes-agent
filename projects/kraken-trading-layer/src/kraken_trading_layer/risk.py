"""Deterministic sizing and account drawdown guardrails. No order execution."""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class RiskDecision:
    approved: bool
    quantity: Decimal
    max_loss: Decimal
    reason: str


def assess_trade(
    *,
    starting_balance: Decimal,
    current_balance: Decimal,
    entry_price: Decimal,
    stop_price: Decimal,
    risk_fraction: Decimal = Decimal("0.05"),
    programme_max_loss_fraction: Decimal = Decimal("0.03"),
    safety_buffer_fraction: Decimal = Decimal("0.50"),
) -> RiskDecision:
    """Size a hypothetical trade against a fraction of remaining programme loss budget.

    This is a planning estimate only. It cannot guarantee a fill or cap losses during gaps.
    Funded's currently documented buy/sell-only interface may not support a stop order.
    """
    values = (starting_balance, current_balance, entry_price, stop_price, risk_fraction,
              programme_max_loss_fraction, safety_buffer_fraction)
    if any(not v.is_finite() for v in values):
        raise ValueError("All risk inputs must be finite decimals")
    if starting_balance <= 0 or current_balance <= 0 or entry_price <= 0 or stop_price <= 0:
        raise ValueError("Balances and prices must be positive")
    if stop_price >= entry_price:
        raise ValueError("For a long-only plan, stop_price must be below entry_price")
    if not (Decimal("0") < risk_fraction <= Decimal("1")):
        raise ValueError("risk_fraction must be in (0, 1]")
    if not (Decimal("0") < programme_max_loss_fraction < Decimal("1")):
        raise ValueError("programme_max_loss_fraction must be in (0, 1)")
    if not (Decimal("0") < safety_buffer_fraction <= Decimal("1")):
        raise ValueError("safety_buffer_fraction must be in (0, 1]")

    loss_floor = starting_balance * (Decimal("1") - programme_max_loss_fraction)
    remaining_budget = current_balance - loss_floor
    if remaining_budget <= 0:
        return RiskDecision(False, Decimal("0"), Decimal("0"), "At or below programme loss floor")

    max_loss = remaining_budget * risk_fraction * safety_buffer_fraction
    per_unit_risk = entry_price - stop_price
    quantity = max_loss / per_unit_risk
    if quantity <= 0:
        return RiskDecision(False, Decimal("0"), Decimal("0"), "Calculated quantity is zero")
    return RiskDecision(True, quantity, max_loss, "Within configured internal risk budget")
