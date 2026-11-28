"""Regime precedence and transition handling.

Precedence (highest first), documented in STRATEGY_ARCHITECTURE.md:

1. ``UNKNOWN``         - mandatory indicator history is missing.
2. ``HIGH_VOLATILITY`` - ABNORMAL volatility without confirmed expansion.
3. ``BREAKOUT_CONFIRMED`` - completed M1 close beyond a valid M5 boundary.
4. ``TREND_BULLISH`` / ``TREND_BEARISH`` - established directional context.
5. ``BREAKOUT_SETUP`` - compressed, valid consolidation, not yet confirmed.
6. ``RANGE``           - valid boundaries with non-directional context.
7. ``LOW_VOLATILITY``  - low volatility without trend, range or breakout.
8. ``TRANSITION``      - everything else (ambiguous; reduced eligibility).

``UNKNOWN`` and ``HIGH_VOLATILITY`` are never automatically tradable.
"""
from __future__ import annotations

from decimal import Decimal
from typing import List, Tuple

from ..config import SymbolProfile
from ..enums import EvidenceOutcome, Regime, Requirement, VolatilityClass
from ..models import (
    BreakoutState,
    Evidence,
    IndicatorSnapshot,
    RangeState,
    RegimeAssessment,
    TrendAssessment,
    VolatilityAssessment,
)
from ..enums import VolatilityClass as _VolatilityClass
from ..numeric import ONE, ZERO, clamp
from .breakout_detector import assess_breakout
from .range_detector import assess_range, range_confidence
from .trend_detector import assess_trend
from .volatility_detector import assess_volatility


def _evidence(code: str, passed: bool, requirement: Requirement = Requirement.MANDATORY,
              detail: str = "") -> Evidence:
    return Evidence(code, requirement,
                    EvidenceOutcome.PASSED if passed else EvidenceOutcome.FAILED, detail)


def detect_regime(m5: IndicatorSnapshot, m1: IndicatorSnapshot,
                  m5_candles, profile: SymbolProfile) -> RegimeAssessment:
    volatility = assess_volatility(m5_candles, profile)
    trend = assess_trend(m5, profile)
    range_state = assess_range(m5, trend, profile)
    breakout = assess_breakout(m5, m1, profile)
    evidence: List[Evidence] = []
    notes: List[str] = []

    have_required = (
        m5.atr is not None and m5.ema_fast is not None and m5.ema_slow is not None
        and m5.candle_count >= profile.min_history_m5
        and m1.candle_count >= max(profile.min_history_m1 // 2, 10)
    )
    if not have_required:
        evidence.append(_evidence("REGIME_DATA_SUFFICIENT", False,
                                  detail="insufficient completed-candle history or indicators"))
        return RegimeAssessment(
            regime=Regime.UNKNOWN, volatility=volatility, confidence=ZERO, trend=trend,
            range_state=range_state, breakout=breakout, evidence=tuple(evidence),
            notes=("UNKNOWN_REGIME_IS_NOT_TRADABLE",),
        )
    evidence.append(_evidence("REGIME_DATA_SUFFICIENT", True))

    if volatility.classification is VolatilityClass.ABNORMAL and not volatility.shock_confirmed:
        evidence.append(_evidence("VOLATILITY_SHOCK_CONFIRMED", False,
                                  detail="abnormal volatility without confirmed expansion"))
        return RegimeAssessment(
            regime=Regime.HIGH_VOLATILITY, volatility=volatility, confidence=Decimal("0.2"),
            trend=trend, range_state=range_state, breakout=breakout,
            evidence=tuple(evidence), notes=("UNCONFIRMED_SHOCK_DEFAULTS_TO_NO_TRADE",),
        )
    evidence.append(_evidence("VOLATILITY_SHOCK_CONFIRMED", True,
                              detail=str(volatility.classification.value)))

    if breakout.state == "CONFIRMED" and breakout.direction is not None:
        distance = breakout.distance_atr or ZERO
        confidence = clamp(Decimal("0.6") + min(distance, ONE) * Decimal("0.4"))
        evidence.append(_evidence("BREAKOUT_CONFIRMED", True,
                                  detail=f"{breakout.direction.value} by {distance:.4f} ATR"))
        return RegimeAssessment(
            regime=Regime.BREAKOUT_CONFIRMED, volatility=volatility, confidence=confidence,
            trend=trend, range_state=range_state, breakout=breakout, evidence=tuple(evidence),
        )

    # A trend regime requires a meaningful EMA separation relative to ATR.
    # Without it, a flat EMA structure is range/transition context, not a trend.
    separation_ok = (m5.ema_separation_atr is not None
                     and m5.ema_separation_atr >= profile.ema_separation_trend_atr)
    evidence.append(_evidence("EMA_SEPARATION_MEANINGFUL", separation_ok,
                              requirement=Requirement.OPTIONAL,
                              detail=f"separation_atr={m5.ema_separation_atr}"))
    if trend.direction == "BULLISH" and separation_ok:
        evidence.append(_evidence("TREND_BULLISH", True, detail=f"strength={trend.strength}"))
        return RegimeAssessment(
            regime=Regime.TREND_BULLISH, volatility=volatility,
            confidence=clamp(Decimal("0.5") + trend.strength / Decimal(2)),
            trend=trend, range_state=range_state, breakout=breakout, evidence=tuple(evidence),
        )
    if trend.direction == "BEARISH" and separation_ok:
        evidence.append(_evidence("TREND_BEARISH", True, detail=f"strength={trend.strength}"))
        return RegimeAssessment(
            regime=Regime.TREND_BEARISH, volatility=volatility,
            confidence=clamp(Decimal("0.5") + trend.strength / Decimal(2)),
            trend=trend, range_state=range_state, breakout=breakout, evidence=tuple(evidence),
        )

    if breakout.state == "SETUP" and range_state.valid:
        evidence.append(_evidence("BREAKOUT_SETUP", True))
        confidence = clamp(Decimal("0.45") + range_confidence(range_state, profile) / Decimal(2))
        return RegimeAssessment(
            regime=Regime.BREAKOUT_SETUP, volatility=volatility, confidence=confidence,
            trend=trend, range_state=range_state, breakout=breakout, evidence=tuple(evidence),
        )

    if range_state.valid:
        evidence.append(_evidence("RANGE_VALID", True))
        return RegimeAssessment(
            regime=Regime.RANGE, volatility=volatility,
            confidence=clamp(Decimal("0.4") + range_confidence(range_state, profile) / Decimal(2)),
            trend=trend, range_state=range_state, breakout=breakout, evidence=tuple(evidence),
        )
    evidence.append(_evidence("RANGE_VALID", False, requirement=Requirement.OPTIONAL,
                              detail="boundaries not qualified"))

    if volatility.classification is VolatilityClass.LOW:
        return RegimeAssessment(
            regime=Regime.LOW_VOLATILITY, volatility=volatility, confidence=Decimal("0.35"),
            trend=trend, range_state=range_state, breakout=breakout, evidence=tuple(evidence),
            notes=("LOW_VOLATILITY",),
        )

    notes.append("AMBIGUOUS_CONTEXT_REDUCED_ELIGIBILITY")
    return RegimeAssessment(
        regime=Regime.TRANSITION, volatility=volatility, confidence=Decimal("0.25"),
        trend=trend, range_state=range_state, breakout=breakout, evidence=tuple(evidence),
        notes=tuple(notes),
    )


def unknown_regime(note: str = "regime not evaluated") -> RegimeAssessment:
    """Neutral UNKNOWN regime used when data cannot even be assessed."""
    return RegimeAssessment(
        regime=Regime.UNKNOWN,
        volatility=VolatilityAssessment(_VolatilityClass.NORMAL, None, None, None, None, False),
        confidence=ZERO,
        trend=TrendAssessment("NONE", ZERO, False, False, False, False, False, False),
        range_state=RangeState(False, None, None, None, None, 0, 0, 0, False),
        breakout=BreakoutState("NONE", None, None, None, False, False),
        evidence=(),
        notes=(note, "UNKNOWN_REGIME_IS_NOT_TRADABLE"),
    )


__all__ = ["detect_regime", "unknown_regime"]
