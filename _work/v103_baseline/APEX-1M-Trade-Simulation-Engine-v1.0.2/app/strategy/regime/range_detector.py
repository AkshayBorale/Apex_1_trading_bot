"""Range qualification: stable boundaries plus non-directional context.

A range must be wide enough to survive realistic costs and produce a usable
reward/risk; a range that is too narrow is recorded as invalid rather than
being silently traded.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Tuple

from ..config import SymbolProfile
from ..models import IndicatorSnapshot, RangeState, TrendAssessment
from ..numeric import ZERO


def assess_range(m5: IndicatorSnapshot, trend: TrendAssessment,
                 profile: SymbolProfile) -> RangeState:
    state = m5.range_state
    if state is None:
        return RangeState(False, None, None, None, None, 0, 0, 0, False)
    reasons: Tuple[str, ...] = ()
    if not state.valid:
        reasons += ("BOUNDARIES_NOT_CONFIRMED",)
    width_ok = (
        state.width_atr is not None
        and profile.range_min_width_atr <= state.width_atr <= profile.range_max_width_atr
    )
    if not width_ok:
        reasons += ("RANGE_WIDTH_OUT_OF_BOUNDS",)
    if state.age_bars < profile.consolidation_min_age:
        reasons += ("RANGE_TOO_YOUNG",)
    # Only a *structurally supported* strong trend invalidates a range. A weak
    # EMA slope inside flat boundaries is noise, not a trend.
    directional = (trend.direction != "NONE" and trend.strength >= Decimal("0.60")
                   and trend.structure_supports)
    if directional:
        reasons += ("DIRECTIONAL_CONTEXT_DOMINATES",)
    valid = not reasons
    return RangeState(
        valid=valid,
        high=state.high,
        low=state.low,
        width=state.width,
        width_atr=state.width_atr,
        touches_high=state.touches_high,
        touches_low=state.touches_low,
        age_bars=state.age_bars,
        compressed=state.compressed,
    )


def range_confidence(state: RangeState, profile: SymbolProfile) -> Decimal:
    """Boundary-participation confidence in [0, 1] (not a probability)."""
    if state.high is None or state.low is None:
        return ZERO
    touches = min(state.touches_high, state.touches_low)
    touch_score = min(Decimal(1), Decimal(touches) / Decimal(max(profile.range_min_touches * 2, 1)))
    age_score = min(Decimal(1), Decimal(state.age_bars) / Decimal(max(profile.consolidation_min_age * 3, 1)))
    return (touch_score * Decimal("0.6") + age_score * Decimal("0.4"))
