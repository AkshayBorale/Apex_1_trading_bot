"""Opportunity type 5: range-boundary rejection.

Never trades a range during an established strong trend, never averages down and
never adds positions. One structural rejection, one stop, one target.
"""
from __future__ import annotations

from decimal import Decimal
from typing import List, Optional, Tuple

from ..enums import BreakoutEntryMode, Direction, RejectionReason, Requirement, StrategyType
from ..models import Evidence, StrategyContext
from ..numeric import ZERO, safe_div
from .base import (
    StrategyBase,
    StrategyDraft,
    StrategyEvaluation,
    ev,
    levels_for,
)


class RangeReversal(StrategyBase):
    strategy_type = StrategyType.RANGE_REVERSAL

    def _pick_target(self, ctx: StrategyContext, direction: Direction, entry: Decimal,
                     low: Decimal, high: Decimal, risk: Decimal
                     ) -> Tuple[Optional[Decimal], Optional[str]]:
        """Prefer the conservative midpoint; use the far boundary only when the
        midpoint cannot clear the net 1:2 gate."""
        from ..costs import estimate_cost, net_reward_risk
        cost = estimate_cost(ctx)
        mid = (high + low) / Decimal(2)
        ordered = [mid, high] if direction is Direction.BUY else [mid, low]
        for target in ordered:
            valid_side = target > entry if direction is Direction.BUY else target < entry
            if not valid_side:
                continue
            ratio = net_reward_risk(abs(target - entry), risk, cost)
            if ratio is not None and ratio >= ctx.profile.min_reward_risk:
                return target, None
        return None, "midpoint and far boundary both fail the net 1:2 gate"

    def _evaluate(self, ctx: StrategyContext) -> StrategyEvaluation:
        profile = ctx.profile
        m5 = ctx.m5_indicators
        m1 = ctx.m1_indicators
        atr = m5.atr
        metrics = m1.last_candle
        candle = ctx.m1_last
        evidence: List[Evidence] = []
        if atr is None or atr <= 0 or metrics is None:
            return self._reject([ev("INDICATORS_AVAILABLE", False)],
                                [RejectionReason.INSUFFICIENT_HISTORY])
        evidence.append(ev("INDICATORS_AVAILABLE", True))

        state = m5.range_state
        if state is None or not state.valid or state.high is None or state.low is None:
            return self._reject([ev("RANGE_VALID", False)], [RejectionReason.RANGE_NOT_CONFIRMED])
        evidence.append(ev("RANGE_VALID", True))
        width_ok = (state.width_atr is not None
                    and profile.range_min_width_atr <= state.width_atr <= profile.range_max_width_atr)
        evidence.append(ev("RANGE_WIDTH_TRADABLE", width_ok,
                           detail=f"width_atr={state.width_atr}"))
        if not width_ok:
            return self._reject(evidence, [RejectionReason.RANGE_NOT_CONFIRMED])
        strong_trend = ctx.regime.trend.direction != "NONE" and \
            ctx.regime.trend.strength >= Decimal("0.60")
        evidence.append(ev("NO_STRONG_TREND", not strong_trend,
                           detail=ctx.regime.trend.direction))
        if strong_trend:
            return self._reject(evidence, [RejectionReason.RANGE_INVALIDATED])
        not_broken = (candle.close <= state.high and candle.close >= state.low)
        evidence.append(ev("RANGE_NOT_BROKEN", not_broken))
        if not_broken is False:
            return self._reject(evidence, [RejectionReason.RANGE_INVALIDATED])

        tolerance = atr * profile.range_tolerance_atr
        at_low = candle.low <= state.low + tolerance
        at_high = candle.high >= state.high - tolerance
        if at_low and metrics.bullish:
            direction = Direction.BUY
        elif at_high and not metrics.bullish:
            direction = Direction.SELL
        else:
            direction = None
        evidence.append(ev("BOUNDARY_REACHED", at_low or at_high,
                           detail=f"low_distance={candle.low - state.low}, high_distance={state.high - candle.high}"))
        evidence.append(ev("REJECTION_CANDLE_DIRECTION", direction is not None))
        if direction is None:
            return self._reject(evidence, [RejectionReason.RANGE_NOT_CONFIRMED])

        if direction is Direction.BUY:
            wick_ok = metrics.lower_wick_ratio >= Decimal("0.25")
            close_ok = metrics.close_location >= Decimal("0.55")
            penetrated = (state.low - candle.low) > atr * profile.range_max_width_atr
        else:
            wick_ok = metrics.upper_wick_ratio >= Decimal("0.25")
            close_ok = metrics.close_location <= Decimal("0.45")
            penetrated = (candle.high - state.high) > atr * profile.range_max_width_atr
        evidence.append(ev("REJECTION_WICK_PRESENT", wick_ok, requirement=Requirement.OPTIONAL))
        evidence.append(ev("REJECTION_CLOSE_LOCATION", close_ok,
                           detail=f"close_location={metrics.close_location}"))
        evidence.append(ev("BOUNDARY_NOT_PENETRATED", not penetrated))
        if not wick_ok or not close_ok:
            return self._reject(evidence, [RejectionReason.RANGE_NOT_CONFIRMED])
        if penetrated:
            return self._reject(evidence, [RejectionReason.RANGE_INVALIDATED])

        buffer = atr * profile.stop_buffer_atr
        entry = ctx.entry_reference
        stop_raw = (min(candle.low, state.low) - buffer if direction is Direction.BUY
                    else max(candle.high, state.high) + buffer)
        stop_atr = safe_div(abs(entry - stop_raw), atr, ZERO) or ZERO
        stop_ok = profile.min_stop_atr <= stop_atr <= profile.max_stop_atr
        evidence.append(ev("STRUCTURAL_STOP_VALID", stop_ok, detail=f"stop={stop_atr} ATR"))
        if not stop_ok:
            return self._reject(evidence, [RejectionReason.STOP_INVALID])

        risk = abs(entry - stop_raw)
        target, reason = self._pick_target(ctx, direction, entry, state.low, state.high, risk)
        evidence.append(ev("TARGET_AVAILABLE", target is not None, detail=reason or "range level"))
        if target is None:
            return self._reject(evidence, [RejectionReason.RR_BELOW_MINIMUM,
                                           RejectionReason.TARGET_INVALID])

        levels, message = levels_for(ctx, direction, stop_raw, target)
        evidence.append(ev("PRICE_GEOMETRY_ALIGNED", levels is not None, detail=message))
        if levels is None:
            return self._reject(evidence, [RejectionReason.TARGET_INVALID])
        entry_final, stop_final, target_final = levels
        return self._accept(StrategyDraft(
            direction=direction,
            entry_mode=BreakoutEntryMode.IMMEDIATE,
            stop_loss=stop_final,
            take_profit=target_final,
            evidence=tuple(evidence),
            notes=("range_reversal",),
        ))
