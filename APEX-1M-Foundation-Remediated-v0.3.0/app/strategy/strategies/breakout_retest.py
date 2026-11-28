"""Opportunity type 4: breakout retest and hold (entry mode B).

A retest is never assumed because price approaches a level. A previously
*confirmed* M1 breakout must exist, price must return to the broken boundary and
a completed rejection candle must hold the level. If the boundary fails the
setup is rejected.
"""
from __future__ import annotations

from decimal import Decimal
from typing import List, Optional

from ..enums import BreakoutEntryMode, Direction, RejectionReason, Requirement, StrategyType
from ..models import Evidence, StrategyContext
from ..numeric import ZERO, safe_div
from .base import (
    StrategyBase,
    StrategyDraft,
    StrategyEvaluation,
    choose_target,
    ev,
    levels_for,
)
from .breakout_event import prior_breakout_event


class BreakoutRetest(StrategyBase):
    strategy_type = StrategyType.BREAKOUT_RETEST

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
            return self._reject([ev("CONSOLIDATION_BOUNDARY_AVAILABLE", False)],
                                [RejectionReason.RETEST_FAILED])
        evidence.append(ev("CONSOLIDATION_BOUNDARY_AVAILABLE", True))

        buffer = atr * profile.breakout_buffer_atr
        # STRAT-06: a retest must reference a previously *confirmed* breakout
        # event; an arbitrary earlier close beyond the boundary is not enough.
        event = prior_breakout_event(ctx, profile)
        direction = event.direction if event is not None else None
        evidence.append(ev("PRIOR_BREAKOUT_CONFIRMED", event is not None,
                           detail=event.event_id if event is not None else "no active event"))
        if event is None:
            return self._reject(evidence, [RejectionReason.RETEST_FAILED])

        boundary = event.boundary
        tolerance = atr * profile.retest_tolerance_atr
        if direction is Direction.BUY:
            returned = candle.low <= boundary + tolerance
            held = candle.close >= boundary
            failed = candle.close < boundary - buffer
            rejection_shape = metrics.lower_wick_ratio >= Decimal("0.25")
            close_ok = metrics.close_location >= Decimal("0.50")
            body_ok = metrics.bullish
        else:
            returned = candle.high >= boundary - tolerance
            held = candle.close <= boundary
            failed = candle.close > boundary + buffer
            rejection_shape = metrics.upper_wick_ratio >= Decimal("0.25")
            close_ok = metrics.close_location <= Decimal("0.50")
            body_ok = not metrics.bullish
        evidence.append(ev("PRICE_RETURNED_TO_BOUNDARY", returned,
                           detail=f"boundary={boundary}"))
        evidence.append(ev("BOUNDARY_HELD", held and not failed))
        evidence.append(ev("RETEST_REJECTION_CANDLE", rejection_shape and body_ok,
                           requirement=Requirement.MANDATORY,
                           detail=f"wick_ratio={metrics.lower_wick_ratio if direction is Direction.BUY else metrics.upper_wick_ratio}"))
        evidence.append(ev("RETEST_CLOSE_LOCATION", close_ok, requirement=Requirement.OPTIONAL))
        if failed:
            return self._reject(evidence, [RejectionReason.RETEST_FAILED])
        if not returned or not held:
            return self._reject(evidence, [RejectionReason.RETEST_FAILED])
        if not (rejection_shape and body_ok and close_ok):
            return self._reject(evidence, [RejectionReason.RETEST_FAILED])

        entry = ctx.entry_reference
        if direction is Direction.BUY:
            stop_raw = min(candle.low, boundary) - buffer
        else:
            stop_raw = max(candle.high, boundary) + buffer
        stop_atr = safe_div(abs(entry - stop_raw), atr, ZERO) or ZERO
        stop_ok = profile.min_stop_atr <= stop_atr <= profile.max_stop_atr
        evidence.append(ev("STRUCTURAL_STOP_VALID", stop_ok, detail=f"stop={stop_atr} ATR"))
        if not stop_ok:
            return self._reject(evidence, [RejectionReason.STOP_INVALID])

        risk = abs(entry - stop_raw)
        target, reasons, note = choose_target(ctx, direction, entry, risk, profile)
        evidence.append(ev("TARGET_AVAILABLE", target is not None and not reasons,
                           detail=note or ""))
        if target is None or reasons:
            return self._reject(evidence, reasons or (RejectionReason.TARGET_INVALID,))

        levels, message = levels_for(ctx, direction, stop_raw, target)
        evidence.append(ev("PRICE_GEOMETRY_ALIGNED", levels is not None, detail=message))
        if levels is None:
            return self._reject(evidence, [RejectionReason.STOP_INVALID])
        entry_final, stop_final, target_final = levels
        return self._accept(StrategyDraft(
            direction=direction,
            entry_mode=BreakoutEntryMode.RETEST,
            stop_loss=stop_final,
            take_profit=target_final,
            evidence=tuple(evidence),
            notes=("breakout_retest",),
        ))
