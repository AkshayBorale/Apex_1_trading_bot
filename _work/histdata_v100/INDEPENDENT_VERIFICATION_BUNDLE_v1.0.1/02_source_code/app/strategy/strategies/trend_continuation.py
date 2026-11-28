"""Opportunity type 1: trend continuation via pullback and confirmation.

A valid entry needs: established M5 trend, an M1 pullback toward *any* validated
value zone (EMA20 / VWAP / structure / prior breakout level, not EMA20 only), a
completed confirmation candle, a structural stop and a realistic target.
"""
from __future__ import annotations

from decimal import Decimal
from typing import List, Optional, Sequence, Tuple

from ..enums import BreakoutEntryMode, Direction, RejectionReason, Requirement, StrategyType
from ..models import Evidence, StrategyContext
from ..numeric import ZERO, safe_div
from .base import (
    StrategyBase,
    StrategyEvaluation,
    choose_target,
    ev,
    extension_atr,
    levels_for,
    recent_extremes,
)

PULLBACK_BARS = 4


class TrendContinuation(StrategyBase):
    strategy_type = StrategyType.TREND_CONTINUATION

    def _evaluate(self, ctx: StrategyContext) -> StrategyEvaluation:
        profile = ctx.profile
        m5 = ctx.m5_indicators
        m1 = ctx.m1_indicators
        atr = m5.atr
        evidence: List[Evidence] = []
        if atr is None or atr <= 0 or m5.ema_fast is None or m1.last_candle is None:
            return self._reject(
                [ev("INDICATORS_AVAILABLE", False, detail="ATR/EMA/candle metrics unavailable")],
                [RejectionReason.INSUFFICIENT_HISTORY])
        evidence.append(ev("INDICATORS_AVAILABLE", True))

        direction = Direction.BUY if ctx.regime.trend.direction == "BULLISH" else (
            Direction.SELL if ctx.regime.trend.direction == "BEARISH" else None)
        evidence.append(ev("TREND_CONTEXT_ESTABLISHED", direction is not None,
                           detail=ctx.regime.trend.direction))
        if direction is None:
            return self._reject(evidence, [RejectionReason.TREND_NOT_CONFIRMED])

        # ── Pullback toward a validated value zone ──────────────────────────
        zones: List[Tuple[str, Decimal]] = [("EMA20", m5.ema_fast)]
        if m5.vwap is not None:
            zones.append(("VWAP", m5.vwap))
        structure = m5.structure
        if structure is not None:
            if direction is Direction.BUY and structure.resistance is not None:
                zones.append(("PRIOR_RESISTANCE", structure.resistance))
            if direction is Direction.SELL and structure.support is not None:
                zones.append(("PRIOR_SUPPORT", structure.support))
        # A value zone only counts when price can actually reach it: a level many
        # ATR away is context, not a pullback target.
        anchor_price = ctx.m1_last.close
        zones = [(name, level) for name, level in zones
                 if abs(level - anchor_price) <= atr * Decimal(3)]
        tolerance = atr * profile.pullback_zone_atr
        recent = ctx.m1.candles[-PULLBACK_BARS:]
        touched_zone = False
        used_zone = ""
        for name, level in zones:
            if direction is Direction.BUY:
                if any(candle.low <= level + tolerance for candle in recent):
                    touched_zone, used_zone = True, name
                    break
            else:
                if any(candle.high >= level - tolerance for candle in recent):
                    touched_zone, used_zone = True, name
                    break
        zone_levels = [level for _, level in zones]
        if not zone_levels:
            return self._reject(evidence + [ev("PULLBACK_TOUCHED_VALUE_ZONE", False,
                                               detail="no value zone within reach")],
                                [RejectionReason.PULLBACK_NOT_CONFIRMED])
        if direction is Direction.BUY:
            deepest = min(candle.low for candle in recent)
            structure_intact = deepest >= min(zone_levels) - tolerance * Decimal(2)
        else:
            highest = max(candle.high for candle in recent)
            structure_intact = highest <= max(zone_levels) + tolerance * Decimal(2)
        evidence.append(ev("PULLBACK_TOUCHED_VALUE_ZONE", touched_zone,
                           detail=used_zone or "no zone touched"))
        evidence.append(ev("PULLBACK_PRESERVES_STRUCTURE", structure_intact,
                           requirement=Requirement.MANDATORY))
        if not touched_zone:
            return self._reject(evidence, [RejectionReason.PULLBACK_NOT_CONFIRMED])
        if not structure_intact:
            return self._reject(evidence, [RejectionReason.STRUCTURE_INVALIDATED])

        # ── Completed confirmation candle ───────────────────────────────────
        candle = ctx.m1_last
        metrics = m1.last_candle
        previous = ctx.m1.candles[-2] if len(ctx.m1) >= 2 else candle
        if direction is Direction.BUY:
            directional = candle.close > candle.open and candle.close > previous.high
            opposing_wick_ok = metrics.upper_wick_ratio <= profile.breakout_max_opposing_wick_ratio
            close_ok = metrics.close_location >= Decimal("0.55")
        else:
            directional = candle.close < candle.open and candle.close < previous.low
            opposing_wick_ok = metrics.lower_wick_ratio <= profile.breakout_max_opposing_wick_ratio
            close_ok = metrics.close_location <= Decimal("0.45")
        evidence.append(ev("CONFIRMATION_CANDLE_COMPLETED", candle.status.value == "COMPLETE"))
        evidence.append(ev("CONFIRMATION_CANDLE_DIRECTIONAL", directional))
        evidence.append(ev("CONFIRMATION_CANDLE_CLOSE_LOCATION", close_ok))
        evidence.append(ev("CONFIRMATION_CANDLE_OPPOSING_WICK", opposing_wick_ok,
                           requirement=Requirement.OPTIONAL,
                           detail=f"wick_ratio_limit={profile.breakout_max_opposing_wick_ratio}"))
        if not directional:
            return self._reject(evidence, [RejectionReason.PULLBACK_NOT_CONFIRMED])
        if not close_ok:
            return self._reject(evidence, [RejectionReason.LOW_MOMENTUM])

        # ── Do not chase an extended candle ─────────────────────────────────
        extension = extension_atr(ctx, ctx.entry_reference)
        extended = extension is None or extension > profile.max_entry_extension_atr
        evidence.append(ev("ENTRY_NOT_EXTENDED", not extended,
                           detail=f"extension_atr={extension}"))
        if metrics.atr_multiple is not None and metrics.atr_multiple > profile.max_candle_atr_multiple:
            evidence.append(ev("CANDLE_NOT_OVERSIZED", False,
                               detail=f"candle={metrics.atr_multiple} ATR"))
            return self._reject(evidence, [RejectionReason.ENTRY_TOO_EXTENDED])
        evidence.append(ev("CANDLE_NOT_OVERSIZED", True))
        if extended:
            return self._reject(evidence, [RejectionReason.ENTRY_TOO_EXTENDED])

        # ── Structural stop ─────────────────────────────────────────────────
        low, high = recent_extremes(ctx, PULLBACK_BARS)
        buffer = atr * profile.stop_buffer_atr
        if direction is Direction.BUY:
            stop_raw = min(low, candle.low) - buffer
        else:
            stop_raw = max(high, candle.high) + buffer
        entry = ctx.entry_reference
        stop_atr = safe_div(abs(entry - stop_raw), atr, ZERO) or ZERO
        stop_ok = profile.min_stop_atr <= stop_atr <= profile.max_stop_atr
        evidence.append(ev("STRUCTURAL_STOP_VALID", stop_ok,
                           detail=f"stop={stop_atr} ATR"))
        if not stop_ok:
            return self._reject(evidence, [RejectionReason.STOP_INVALID])

        risk = abs(entry - stop_raw)
        target, target_reasons, target_note = choose_target(ctx, direction, entry, risk, profile)
        evidence.append(ev("TARGET_AVAILABLE", target is not None, detail=target_note or ""))
        if target is None or target_reasons:
            return self._reject(evidence, target_reasons or [RejectionReason.TARGET_INVALID])

        levels, message = levels_for(ctx, direction, stop_raw, target)
        evidence.append(ev("PRICE_GEOMETRY_ALIGNED", levels is not None, detail=message))
        if levels is None:
            return self._reject(evidence, [RejectionReason.STOP_INVALID])
        entry_final, stop_final, target_final = levels
        return self._accept_draft(ctx, direction, evidence, entry_final, stop_final, target_final)

    def _accept_draft(self, ctx, direction, evidence, entry, stop, target) -> StrategyEvaluation:
        from .base import StrategyDraft
        return self._accept(StrategyDraft(
            direction=direction,
            entry_mode=BreakoutEntryMode.IMMEDIATE,
            stop_loss=stop,
            take_profit=target,
            evidence=tuple(evidence),
            notes=("pullback_continuation",),
        ))
