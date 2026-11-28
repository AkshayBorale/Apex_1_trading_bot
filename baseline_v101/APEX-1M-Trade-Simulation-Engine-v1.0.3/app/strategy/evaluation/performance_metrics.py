"""Trading performance metrics in R units, with explicit cost sensitivity.

Chronology (STRAT-09)
---------------------
Drawdown and consecutive-loss statistics depend on sequence, so the caller's
list order is never trusted.  Outcomes are validated, the resolved ones are
sorted by ``(resolved_at, signal_id)`` and unresolved outcomes are reported
separately (they are never counted as a win or a loss and never enter the
equity curve).

Ordering policy: ascending resolution timestamp, then ascending ``signal_id``
as a stable tie-breaker.  Duplicate signal identities and resolved outcomes
without a timestamp are rejected rather than silently accepted.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from ...market_data.clock import require_utc
from ..numeric import ZERO, safe_div
from .outcome_tracker import TradeOutcome


@dataclass(frozen=True)
class PerformanceSummary:
    trades: int
    resolved: int
    unresolved: int
    wins: int
    losses: int
    breakeven: int
    win_rate: Optional[Decimal]
    average_win_r: Optional[Decimal]
    average_loss_r: Optional[Decimal]
    expectancy_r: Optional[Decimal]
    profit_factor: Optional[Decimal]
    max_drawdown_r: Decimal
    average_reward_risk: Optional[Decimal]
    max_mae_r: Decimal
    max_mfe_r: Decimal
    max_consecutive_losses: int


def _is_utc(value) -> bool:
    return (isinstance(value, datetime) and value.tzinfo is not None
            and value.utcoffset() == timezone.utc.utcoffset(None))


def _ordered_resolved(outcomes: Sequence[TradeOutcome]) -> List[TradeOutcome]:
    """Validate identities and return resolved outcomes in chronological order."""
    if not isinstance(outcomes, Sequence):
        raise ValueError("outcomes must be a sequence")
    seen_ids = set()
    resolved: List[Tuple[datetime, str, TradeOutcome]] = []
    for outcome in outcomes:
        if not isinstance(outcome, TradeOutcome):
            raise ValueError("OUTCOME_REQUIRED")
        if type(outcome.signal_id) is not str or not outcome.signal_id:
            raise ValueError("OUTCOME_MISSING_IDENTITY")
        if outcome.signal_id in seen_ids:
            raise ValueError("DUPLICATE_OUTCOME_IDENTITY")
        seen_ids.add(outcome.signal_id)
        if not outcome.resolved:
            continue
        if outcome.resolved_at is None:
            raise ValueError("RESOLVED_OUTCOME_WITHOUT_TIMESTAMP")
        if not _is_utc(outcome.resolved_at):
            raise ValueError("OUTCOME_TIMESTAMP_NOT_UTC")
        resolved.append((require_utc(outcome.resolved_at), outcome.signal_id, outcome))
    resolved.sort(key=lambda item: (item[0], item[1]))
    return [outcome for _, _, outcome in resolved]


def _drawdown(values: Sequence[Decimal]) -> Decimal:
    peak = ZERO
    equity = ZERO
    worst = ZERO
    for value in values:
        equity += value
        peak = max(peak, equity)
        worst = max(worst, peak - equity)
    return worst


def _max_consecutive_losses(values: Sequence[Decimal]) -> int:
    worst = 0
    current = 0
    for value in values:
        if value < 0:
            current += 1
            worst = max(worst, current)
        else:
            current = 0
    return worst


def summarize(outcomes: Sequence[TradeOutcome], cost_multiplier: Decimal = Decimal("1")
              ) -> PerformanceSummary:
    if type(cost_multiplier) is not Decimal or not cost_multiplier.is_finite() or cost_multiplier < 0:
        raise ValueError("cost_multiplier must be a non-negative finite Decimal")
    ordered = _ordered_resolved(outcomes)
    resolved_values = [item.gross_r_multiple - item.cost_r * cost_multiplier
                       for item in ordered]
    unresolved = [item for item in outcomes if not item.resolved]
    wins = [value for value in resolved_values if value > 0]
    losses = [value for value in resolved_values if value < 0]
    breakeven = [value for value in resolved_values if value == 0]
    win_rate = safe_div(Decimal(len(wins)), Decimal(len(ordered))) if ordered else None
    average_win = safe_div(sum(wins, ZERO), Decimal(len(wins))) if wins else None
    average_loss = safe_div(sum(losses, ZERO), Decimal(len(losses))) if losses else None
    loss_rate = safe_div(Decimal(len(losses)), Decimal(len(ordered))) if ordered else None
    expectancy = None
    if ordered and win_rate is not None and loss_rate is not None:
        win_component = win_rate * (average_win or ZERO)
        loss_component = loss_rate * abs(average_loss or ZERO)
        expectancy = win_component - loss_component
    gross_win = sum(wins, ZERO)
    gross_loss = abs(sum(losses, ZERO))
    profit_factor = safe_div(gross_win, gross_loss) if gross_loss > 0 else None
    rr_values = []
    for item in ordered:
        distance = (item.target - item.entry if item.direction.value == "BUY"
                    else item.entry - item.target)
        value = safe_div(distance, item.risk_distance)
        if value is not None:
            rr_values.append(value)
    return PerformanceSummary(
        trades=len(outcomes),
        resolved=len(ordered),
        unresolved=len(unresolved),
        wins=len(wins),
        losses=len(losses),
        breakeven=len(breakeven),
        win_rate=win_rate,
        average_win_r=average_win,
        average_loss_r=average_loss,
        expectancy_r=expectancy,
        profit_factor=profit_factor,
        max_drawdown_r=_drawdown(resolved_values),
        average_reward_risk=safe_div(sum(rr_values, ZERO), Decimal(len(rr_values))) if rr_values else None,
        max_mae_r=max((item.mae_r for item in ordered), default=ZERO),
        max_mfe_r=max((item.mfe_r for item in ordered), default=ZERO),
        max_consecutive_losses=_max_consecutive_losses(resolved_values),
    )


def cost_sensitivity(outcomes: Sequence[TradeOutcome],
                     multipliers: Sequence[Decimal] = (Decimal("0"), Decimal("1"),
                                                       Decimal("2"), Decimal("3"))
                     ) -> Dict[str, Optional[Decimal]]:
    """Expectancy per trade under scaled transaction costs (stress scenarios)."""
    result: Dict[str, Optional[Decimal]] = {}
    for multiplier in multipliers:
        summary = summarize(outcomes, multiplier)
        result[str(multiplier)] = summary.expectancy_r
    return result


__all__ = ["PerformanceSummary", "cost_sensitivity", "summarize"]
