"""Transaction-cost estimation for net-aware reward/risk.

Cost model (STRAT-04)
---------------------
The engine uses midpoint reference prices.  For midpoint pricing the base
round-trip spread cost is **one full spread**, charged half on entry and half
on exit::

    bid = 100.00, ask = 100.20  ->  full spread 0.20
    entry cost 0.10 + exit cost 0.10 = round-trip 0.20

A multiplier greater than 1 is an explicit **stress** scenario (2x, 3x), never
the base model.  ``cost_sensitivity`` in the performance report applies those
multipliers.

Offline APEX-1M has no commission, swap or realised-slippage feed.  Those are
recorded as **unknown**, never invented as zero-cost truth: ``available`` is
False and every report must disclose the limitation.  Only the observed bid/ask
spread is treated as a real, measurable cost.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional, Tuple

from .models import StrategyContext
from .numeric import ZERO, safe_div


@dataclass(frozen=True)
class CostEstimate:
    spread_price: Decimal
    entry_cost: Decimal
    exit_cost: Decimal
    commission: Optional[Decimal]
    slippage: Optional[Decimal]
    available: bool
    source: str
    limitations: Tuple[str, ...] = ()
    spread_multiplier: Decimal = Decimal("1")

    @property
    def total(self) -> Decimal:
        extra = (self.commission or ZERO) + (self.slippage or ZERO)
        return self.entry_cost + self.exit_cost + extra

    @property
    def round_trip_spread(self) -> Decimal:
        return self.entry_cost + self.exit_cost


SPREAD_ONLY = "SPREAD_ONLY_PROVISIONAL"
BASE_SPREAD_MULTIPLIER = Decimal("1")
STRESS_SPREAD_MULTIPLIERS = (Decimal("2"), Decimal("3"))


def estimate_cost(ctx: StrategyContext, spread_multiplier: Decimal = BASE_SPREAD_MULTIPLIER
                  ) -> CostEstimate:
    """Estimate measured spread cost at midpoint pricing.

    ``spread_multiplier`` must be a positive finite Decimal.  Values above 1
    are stress scenarios, never the base cost of a normal round trip.
    """
    if type(spread_multiplier) is not Decimal or not spread_multiplier.is_finite() \
            or spread_multiplier <= 0:
        raise ValueError("spread_multiplier must be a positive finite Decimal")
    spread = ctx.spread_price
    if spread is None:
        return CostEstimate(ZERO, ZERO, ZERO, None, None, False, "UNAVAILABLE",
                            ("no validated bid/ask",), spread_multiplier)
    half = spread / Decimal(2)
    entry = half * spread_multiplier
    exit_cost = half * spread_multiplier
    limitations = ["commission unavailable", "swap unavailable",
                   "realised slippage unavailable"]
    if spread_multiplier != BASE_SPREAD_MULTIPLIER:
        limitations.append(f"stress scenario: spread multiplied by {spread_multiplier}")
    return CostEstimate(
        spread_price=spread,
        entry_cost=entry,
        exit_cost=exit_cost,
        commission=None,
        slippage=None,
        available=True,
        source=SPREAD_ONLY,
        limitations=tuple(limitations),
        spread_multiplier=spread_multiplier,
    )


def required_gross_reward(risk_distance: Decimal, cost: CostEstimate,
                          minimum_rr: Decimal) -> Optional[Decimal]:
    """Gross reward needed to clear ``minimum_rr`` *after* estimated costs."""
    if risk_distance <= 0 or minimum_rr <= 0:
        return None
    net_risk = risk_distance + cost.entry_cost
    return minimum_rr * net_risk + cost.exit_cost


def net_reward_risk(gross_reward: Decimal, risk_distance: Decimal,
                    cost: CostEstimate) -> Optional[Decimal]:
    """Net-aware reward/risk: rewards lose exit cost, risk gains entry cost."""
    if risk_distance <= 0:
        return None
    net_reward = gross_reward - cost.exit_cost
    net_risk = risk_distance + cost.entry_cost
    if net_reward <= 0 or net_risk <= 0:
        return None
    return safe_div(net_reward, net_risk)


__all__ = [
    "BASE_SPREAD_MULTIPLIER", "CostEstimate", "SPREAD_ONLY", "STRESS_SPREAD_MULTIPLIERS",
    "estimate_cost", "net_reward_risk", "required_gross_reward",
]
