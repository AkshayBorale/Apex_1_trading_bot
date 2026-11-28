"""Volatility suitability. High volatility is not automatically rejected: only
an *unconfirmed* abnormal shock defaults to NO_TRADE."""
from __future__ import annotations

from decimal import Decimal

from ..config import SymbolProfile
from ..enums import EvidenceOutcome, RejectionReason, Requirement, VolatilityClass
from ..models import Evidence, StrategyContext
from ..numeric import ZERO, safe_div
from .base import FilterOutcome, fail


def check_volatility(ctx: StrategyContext, profile: SymbolProfile,
                     risk_distance: Decimal) -> FilterOutcome:
    atr = ctx.m5_indicators.atr
    evidence = [Evidence("ATR_VALID", Requirement.MANDATORY,
                         EvidenceOutcome.PASSED if atr is not None and atr > 0
                         else EvidenceOutcome.FAILED, f"atr={atr}")]
    if atr is None or atr <= 0:
        return FilterOutcome(False, tuple(evidence), (RejectionReason.HIGH_VOLATILITY,))

    volatility = ctx.regime.volatility
    shock_ok = not (volatility.classification is VolatilityClass.ABNORMAL
                    and not volatility.shock_confirmed)
    evidence.append(Evidence("UNCONFIRMED_SHOCK_ABSENT", Requirement.MANDATORY,
                             EvidenceOutcome.PASSED if shock_ok else EvidenceOutcome.FAILED,
                             f"classification={volatility.classification.value}"))
    if not shock_ok:
        return FilterOutcome(False, tuple(evidence), (RejectionReason.HIGH_VOLATILITY,))

    stop_atr = safe_div(risk_distance, atr, ZERO) or ZERO
    stop_ok = profile.min_stop_atr <= stop_atr <= profile.max_stop_atr
    evidence.append(Evidence("STOP_COMPATIBLE_WITH_VOLATILITY", Requirement.MANDATORY,
                             EvidenceOutcome.PASSED if stop_ok else EvidenceOutcome.FAILED,
                             f"stop={stop_atr} ATR"))
    if not stop_ok:
        return FilterOutcome(False, tuple(evidence), (RejectionReason.STOP_INVALID,))

    metrics = ctx.m1_indicators.last_candle
    candle_atr = (metrics.total_range / atr) if metrics is not None else None
    extended = candle_atr is not None and candle_atr > profile.max_breakout_candle_atr
    evidence.append(Evidence("ENTRY_CANDLE_NOT_OVERSIZED", Requirement.MANDATORY,
                             EvidenceOutcome.PASSED if not extended else EvidenceOutcome.FAILED,
                             f"candle_atr={candle_atr}"))
    if extended:
        return FilterOutcome(False, tuple(evidence), (RejectionReason.ENTRY_TOO_EXTENDED,))

    if volatility.classification is VolatilityClass.LOW:
        low_ok = stop_atr >= profile.min_stop_atr
        evidence.append(Evidence("LOW_VOLATILITY_ACCEPTABLE", Requirement.OPTIONAL,
                                 EvidenceOutcome.PASSED if low_ok else EvidenceOutcome.FAILED,
                                 "low volatility with a compressed stop"))
    return FilterOutcome(True, tuple(evidence), ())
