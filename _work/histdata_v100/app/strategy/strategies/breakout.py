"""Opportunity type 3: confirmed breakout from consolidation (immediate entry).

Requires a completed M1 close beyond the M5 boundary plus buffer. No EMA20
pullback, no RSI recovery and no higher-timeframe alignment is required.
"""
from __future__ import annotations

from decimal import Decimal
from typing import List

from ..enums import (
    BreakoutEntryMode,
    Direction,
    EvidenceOutcome,
    RejectionReason,
    Requirement,
    StrategyType,
)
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
from .breakout_event import active_breakout_event


class Breakout(StrategyBase):
    strategy_type = StrategyType.BREAKOUT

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
        boundary_ok = state is not None and state.high is not None and state.low is not None
        evidence.append(ev("CONSOLIDATION_BOUNDARY_AVAILABLE", boundary_ok))
        if not boundary_ok:
            return self._reject(evidence, [RejectionReason.BREAKOUT_NOT_CONFIRMED])
        width_ok = (state.width_atr is not None
                    and state.width_atr <= profile.consolidation_max_width_atr)
        evidence.append(ev("CONSOLIDATION_COMPRESSED", width_ok,
                           requirement=Requirement.OPTIONAL,
                           detail=f"width_atr={state.width_atr}"))
        evidence.append(ev("CONSOLIDATION_AGE_SUFFICIENT",
                           state.age_bars >= profile.consolidation_min_age,
                           requirement=Requirement.OPTIONAL,
                           detail=f"age_bars={state.age_bars}"))
        if not width_ok:
            return self._reject(evidence, [RejectionReason.BREAKOUT_NOT_CONFIRMED])

        buffer = atr * profile.breakout_buffer_atr
        upper = state.high + buffer
        lower = state.low - buffer
        if candle.close > upper and metrics.bullish:
            direction = Direction.BUY
        elif candle.close < lower and not metrics.bullish:
            direction = Direction.SELL
        else:
            direction = None
        evidence.append(ev("COMPLETED_CLOSE_BEYOND_BOUNDARY", direction is not None,
                           detail=f"close={candle.close} upper={upper} lower={lower}"))
        if direction is None:
            false_break = (candle.high > state.high and candle.close <= state.high) or \
                          (candle.low < state.low and candle.close >= state.low)
            evidence.append(ev("NO_WICK_ONLY_BREACH", not false_break))
            return self._reject(evidence, [RejectionReason.BREAKOUT_NOT_CONFIRMED]
                                + ([RejectionReason.FALSE_BREAKOUT] if false_break else []))

        body_ok = metrics.body_ratio >= profile.breakout_min_body_ratio
        evidence.append(ev("BREAKOUT_BODY_SUFFICIENT", body_ok,
                           detail=f"body_ratio={metrics.body_ratio}"))
        if direction is Direction.BUY:
            close_ok = metrics.close_location >= profile.breakout_min_close_location
            wick_ok = metrics.upper_wick_ratio <= profile.breakout_max_opposing_wick_ratio
        else:
            close_ok = metrics.close_location <= Decimal(1) - profile.breakout_min_close_location
            wick_ok = metrics.lower_wick_ratio <= profile.breakout_max_opposing_wick_ratio
        evidence.append(ev("BREAKOUT_CLOSE_LOCATION", close_ok,
                           detail=f"close_location={metrics.close_location}"))
        evidence.append(ev("BREAKOUT_NOT_OVEREXTENDED_WICK", wick_ok,
                           requirement=Requirement.OPTIONAL))
        if not body_ok:
            return self._reject(evidence, [RejectionReason.FALSE_BREAKOUT])
        if not close_ok:
            return self._reject(evidence, [RejectionReason.FALSE_BREAKOUT])
        # Judge the breakout candle against the *context* (M5) ATR, which is the
        # frame used for the stop and target, not against the local M1 ATR.
        candle_range_atr = metrics.total_range / ctx.atr
        if candle_range_atr > profile.max_breakout_candle_atr:
            evidence.append(ev("BREAKOUT_CANDLE_NOT_OVERSIZED", False,
                               detail=f"candle={candle_range_atr} M5 ATR"))
            return self._reject(evidence, [RejectionReason.ENTRY_TOO_EXTENDED])
        evidence.append(ev("BREAKOUT_CANDLE_NOT_OVERSIZED", True,
                           detail=f"candle={candle_range_atr} M5 ATR"))

        # STRAT-07: the candidate belongs to a deterministic breakout event.
        # Continuation candles beyond the same boundary share the original
        # event identity, so event-level deduplication can suppress repeats.
        event = active_breakout_event(ctx, profile)
        event_ok = event is not None and event.direction is direction
        evidence.append(ev("BREAKOUT_EVENT_CONFIRMED", event_ok,
                           detail=event.event_id if event is not None else "no confirmed event"))
        if not event_ok:
            return self._reject(evidence, [RejectionReason.BREAKOUT_NOT_CONFIRMED])

        # Volume expansion is supporting evidence only; absence is recorded.
        relative = m1.relative_volume
        if relative is None:
            evidence.append(Evidence("VOLUME_EXPANSION", Requirement.OPTIONAL,
                                     EvidenceOutcome.MISSING,
                                     "provider volume unavailable"))
        else:
            evidence.append(ev("VOLUME_EXPANSION", relative >= profile.min_relative_volume,
                               requirement=Requirement.OPTIONAL,
                               detail=f"relative_volume={relative}"))

        boundary = state.high if direction is Direction.BUY else state.low
        if direction is Direction.BUY:
            stop_raw = min(candle.low, boundary) - buffer
        else:
            stop_raw = max(candle.high, boundary) + buffer
        entry = ctx.entry_reference
        stop_atr = safe_div(abs(entry - stop_raw), atr, ZERO) or ZERO
        stop_ok = profile.min_stop_atr <= stop_atr <= profile.max_stop_atr
        evidence.append(ev("STRUCTURAL_STOP_VALID", stop_ok, detail=f"stop={stop_atr} ATR"))
        if not stop_ok:
            return self._reject(evidence, [RejectionReason.STOP_INVALID])

        risk = abs(entry - stop_raw)
        measured = (boundary + (state.width or ZERO) if direction is Direction.BUY
                    else boundary - (state.width or ZERO))
        measured_distance = ((measured - entry) if direction is Direction.BUY
                             else (entry - measured))
        evidence.append(ev("MEASURED_MOVE_HAS_ROOM", measured_distance > 0,
                           requirement=Requirement.INFORMATIONAL,
                           detail=f"measured_move_distance={measured_distance}"))
        target, reasons, note = choose_target(ctx, direction, entry, risk, profile)
        evidence.append(ev("TARGET_AVAILABLE", target is not None and not reasons,
                           detail=note or ""))
        if target is None or reasons:
            return self._reject(evidence, reasons or (RejectionReason.TARGET_INVALID,))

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
            notes=("breakout_immediate", event.event_id),
            breakout_event_id=event.event_id,
        ))
