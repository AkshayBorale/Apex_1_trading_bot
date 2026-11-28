"""Explicit cost accounting for simulated trades (v1.0.3).

Entry and exit spreads are accounted for independently.  For BID/ASK feeds the
entry spread is observed on the entry bar and the exit spread on the exit bar;
the round-trip spread charge is `(entry_spread + exit_spread) / 2` per unit of
price, which is exactly the difference between the mid-reference P&L and the
executable-side P&L.

SIM-04 v1.0.3: the observed exit spread is charged as observed.  It is never
replaced by the entry spread, even when it is narrower.  The spread at an
intrabar stop/target touch is still not observable from OHLC; the exit bar's
first observable spread remains the documented proxy.  No tick-level spread
data is invented.

A `CostSchedule` states whether commission, swap and slippage are actually
available; unavailable costs stay `None` and the fully adjusted tier is not
produced.  Multipliers 2x and 3x are stress scenarios, never the base result.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from ..market_data.models import SymbolMetadata
from ..strategy.enums import Direction
from .enums import DataBasis
from .models import CostSchedule, QuoteBar

ZERO = Decimal("0")
TWO = Decimal("2")


@dataclass(frozen=True)
class CostBreakdown:
    entry_spread: Decimal
    exit_spread: Decimal
    round_trip_spread: Decimal
    spread_multiplier: Decimal
    gross_pnl: Decimal
    executed_pnl: Decimal
    spread_cost: Decimal
    spread_adjusted_pnl: Decimal
    commission_cost: Optional[Decimal]
    swap_cost: Optional[Decimal]
    slippage_cost: Optional[Decimal]
    fully_adjusted_pnl: Optional[Decimal]


def contract_unit_value(metadata: SymbolMetadata) -> Decimal:
    """Account-currency value of one price unit for one lot.

    Uses the validated broker contract size, or the tick-value/tick-size
    economics when contract size is absent.  Never invents a specification.
    """
    if metadata.contract_size is not None:
        return metadata.contract_size
    if metadata.tick_value is not None:
        return metadata.tick_value / metadata.tick_size
    raise ValueError("METADATA_INCOMPLETE: contract size and tick value are unavailable")


def gross_pnl(direction: Direction, entry: Decimal, exit_price: Decimal,
              volume: Decimal, unit_value: Decimal) -> Decimal:
    if direction is Direction.BUY:
        return (exit_price - entry) * volume * unit_value
    return (entry - exit_price) * volume * unit_value


def spread_price(bar: QuoteBar, schedule: CostSchedule) -> Optional[Decimal]:
    """Entry spread: observed at the bar open, or the explicit MID-only spread."""
    if bar.data_basis is DataBasis.BID_ASK:
        return bar.ask.open - bar.bid.open
    return schedule.mid_spread


def observed_exit_spread(bar: QuoteBar, *, schedule: CostSchedule) -> Decimal:
    """Charge the exit spread observed on the exit bar, exactly once.

    BID/ASK: the exit bar's first observable spread (ask.open - bid.open).  A
    narrower exit spread is *not* replaced by the entry spread and a wider one
    is not replaced either; the two sides are independent observations.
    MID-only: the explicit observed spread is required and is used on both
    sides.  The spread at an intrabar stop/target touch is not observable from
    OHLC, so the exit bar's first spread remains the documented proxy; no tick
    is fabricated.
    """
    if bar.data_basis is DataBasis.BID_ASK:
        return bar.ask.open - bar.bid.open
    if schedule.mid_spread is None:
        raise ValueError("SPREAD_UNAVAILABLE: MID-only exit requires an explicit spread")
    return schedule.mid_spread


def conservative_exit_spread(bar: QuoteBar, *, entry_spread: Decimal,
                             schedule: CostSchedule) -> Decimal:
    """Deprecated v1.0.2 alias retained for external callers.

    v1.0.2 floored the exit spread at the entry spread, which replaced a
    variable exit spread with the entry spread.  SIM-04 v1.0.3 corrects that;
    ``entry_spread`` is accepted only for signature compatibility and never
    overrides the observed exit spread.
    """
    _ = entry_spread
    return observed_exit_spread(bar, schedule=schedule)


def compute_costs(*, data_basis: DataBasis, gross_pnl_value: Decimal,
                  executed_pnl_value: Decimal, entry_spread: Decimal,
                  exit_spread: Decimal, volume: Decimal, unit_value: Decimal,
                  tick_size: Decimal, holding_days: int,
                  schedule: CostSchedule) -> CostBreakdown:
    if type(holding_days) is not int or holding_days < 0:
        raise ValueError("holding_days must be a non-negative integer")
    for name, value in (("entry_spread", entry_spread), ("exit_spread", exit_spread)):
        if type(value) is not Decimal or not value.is_finite() or value < 0:
            raise ValueError(f"{name} must be a non-negative finite Decimal")
    if data_basis not in (DataBasis.BID_ASK, DataBasis.MID_ONLY):
        raise ValueError("invalid data basis")
    multiplier = schedule.spread_multiplier

    # One round trip pays half of the entry spread and half of the exit spread.
    round_trip_spread = entry_spread + exit_spread
    base_spread = round_trip_spread / TWO * volume * unit_value
    spread_cost = base_spread * multiplier
    spread_adjusted = gross_pnl_value - spread_cost

    if data_basis is DataBasis.BID_ASK:
        mid_basis_gap = gross_pnl_value - executed_pnl_value
        if mid_basis_gap != base_spread:
            raise ValueError(
                "cost reconciliation failed: mid/executable gap "
                f"{mid_basis_gap} != observed round-trip spread {base_spread}")

    commission = (schedule.commission_per_lot_rt * volume
                  if schedule.commission_per_lot_rt is not None else None)
    swap = (schedule.swap_per_lot_per_day * volume * Decimal(holding_days)
            if schedule.swap_per_lot_per_day is not None else None)
    slippage = (schedule.slippage_ticks_per_side * tick_size * unit_value * volume
                * TWO if schedule.slippage_ticks_per_side is not None else None)
    fully = None
    if commission is not None and swap is not None and slippage is not None:
        fully = spread_adjusted - commission - swap - slippage
    return CostBreakdown(
        entry_spread=entry_spread,
        exit_spread=exit_spread,
        round_trip_spread=round_trip_spread,
        spread_multiplier=multiplier,
        gross_pnl=gross_pnl_value,
        executed_pnl=executed_pnl_value,
        spread_cost=spread_cost,
        spread_adjusted_pnl=spread_adjusted,
        commission_cost=commission,
        swap_cost=swap,
        slippage_cost=slippage,
        fully_adjusted_pnl=fully,
    )


def stress_r(gross: Decimal, spread_cost: Decimal, risk_amount: Decimal,
             multiplier: Decimal) -> Decimal:
    base = spread_cost / (multiplier if multiplier else Decimal("1"))
    return (gross - base * multiplier) / risk_amount


__all__ = [
    "CostBreakdown", "compute_costs", "conservative_exit_spread",
    "contract_unit_value", "gross_pnl", "observed_exit_spread", "spread_price",
    "stress_r",
]
