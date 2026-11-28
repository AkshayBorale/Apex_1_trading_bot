"""Opportunity type 2: momentum continuation.

An independent entry path for strong directional movement when no deep pullback
occurred. It must not chase an oversized candle and must not mistake one large
bar for a durable trend: a directional context or a confirmed expansion is
required as well.
"""
from __future__ import annotations

from decimal import Decimal
from typing import List

from ..enums import BreakoutEntryMode, Direction, RejectionReason, Requirement, StrategyType
from ..models import Evidence, StrategyContext
from ..numeric import ZERO, safe_div
from .base import (
    StrategyBase,
    StrategyDraft,
    StrategyEvaluation,
    choose_target,
    ev,
    extension_atr,
    levels_for,
    recent_extremes,
)

CONFIRMATION_BARS = 3


class MomentumContinuation(StrategyBase):
    strategy_type = StrategyType.MOMENTUM_CONTINUATION

    def _evaluate(self, ctx: StrategyContext) -> StrategyEvaluation:
        profile = ctx.profile
        m5 = ctx.m5_indicators
        m1 = ctx.m1_indicators
        atr = m5.atr
        metrics = m1.last_candle
        evidence: List[Evidence] = []
        if atr is None or atr <= 0 or metrics is None:
            return self._reject([ev("INDICATORS_AVAILABLE", False)],
                                [RejectionReason.INSUFFICIENT_HISTORY])
        evidence.append(ev("INDICATORS_AVAILABLE", True))

        if ctx.regime.trend.direction == "BULLISH":
            direction = Direction.BUY
        elif ctx.regime.trend.direction == "BEARISH":
            direction = Direction.SELL
        elif ctx.regime.breakout.state == "CONFIRMED" and ctx.regime.breakout.direction is not None:
            direction = ctx.regime.breakout.direction
        else:
            direction = None
        evidence.append(ev("DIRECTIONAL_CONTEXT_ESTABLISHED", direction is not None,
                           detail=ctx.regime.trend.direction))
        if direction is None:
            return self._reject(evidence, [RejectionReason.TREND_NOT_CONFIRMED])

        bull_candle = metrics.bullish if direction is Direction.BUY else not metrics.bullish
        evidence.append(ev("CANDLE_DIRECTION_ALIGNED", bull_candle))
        evidence.append(ev("CANDLE_BODY_SUFFICIENT",
                           metrics.body_ratio >= profile.momentum_min_body_ratio,
                           detail=f"body_ratio={metrics.body_ratio}"))
        close_ok = (metrics.close_location >= profile.momentum_min_close_location
                    if direction is Direction.BUY
                    else metrics.close_location <= Decimal(1) - profile.momentum_min_close_location)
        evidence.append(ev("CLOSE_AT_DIRECTIONAL_EXTREME", close_ok,
                           detail=f"close_location={metrics.close_location}"))
        opposing = (metrics.upper_wick_ratio if direction is Direction.BUY
                    else metrics.lower_wick_ratio)
        opposing_ok = opposing <= profile.momentum_max_opposing_wick_ratio
        evidence.append(ev("NO_EXCESSIVE_OPPOSING_WICK", opposing_ok,
                           detail=f"opposing_wick_ratio={opposing}"))
        if not bull_candle or metrics.body_ratio < profile.momentum_min_body_ratio:
            return self._reject(evidence, [RejectionReason.LOW_MOMENTUM])
        if not close_ok or not opposing_ok:
            return self._reject(evidence, [RejectionReason.LOW_MOMENTUM])

        extension = extension_atr(ctx, ctx.entry_reference)
        oversize = (metrics.atr_multiple is not None
                    and metrics.atr_multiple > profile.max_candle_atr_multiple)
        evidence.append(ev("ENTRY_NOT_EXTENDED", not oversize and extension is not None
                           and extension <= profile.momentum_max_extension_atr,
                           detail=f"extension_atr={extension}, candle_atr={metrics.atr_multiple}"))
        if oversize or extension is None or extension > profile.momentum_max_extension_atr:
            return self._reject(evidence, [RejectionReason.ENTRY_TOO_EXTENDED])

        low, high = recent_extremes(ctx, CONFIRMATION_BARS)
        buffer = atr * profile.stop_buffer_atr
        candle = ctx.m1_last
        entry = ctx.entry_reference
        stop_raw = (min(low, candle.low) - buffer if direction is Direction.BUY
                    else max(high, candle.high) + buffer)
        stop_atr = safe_div(abs(entry - stop_raw), atr, ZERO) or ZERO
        stop_ok = profile.min_stop_atr <= stop_atr <= profile.max_stop_atr
        evidence.append(ev("STRUCTURAL_STOP_VALID", stop_ok, detail=f"stop={stop_atr} ATR"))
        if not stop_ok:
            return self._reject(evidence, [RejectionReason.STOP_INVALID])

        risk = abs(entry - stop_raw)
        target, reasons, note = choose_target(ctx, direction, entry, risk, profile)
        evidence.append(ev("TARGET_AVAILABLE", target is not None, detail=note or ""))
        if target is None or reasons:
            return self._reject(evidence, reasons or [RejectionReason.TARGET_INVALID])

        levels, message = levels_for(ctx, direction, stop_raw, target)
        evidence.append(ev("PRICE_GEOMETRY_ALIGNED", levels is not None, detail=message))
        if levels is None:
            return self._reject(evidence, [RejectionReason.STOP_INVALID])
        entry_final, stop_final, target_final = levels
        return self._accept(StrategyDraft(
            direction=direction,
            entry_mode=BreakoutEntryMode.IMMEDIATE,
            stop_loss=stop_final,
            take_profit=target_final,
            evidence=tuple(evidence),
            notes=("momentum_continuation",),
        ))
