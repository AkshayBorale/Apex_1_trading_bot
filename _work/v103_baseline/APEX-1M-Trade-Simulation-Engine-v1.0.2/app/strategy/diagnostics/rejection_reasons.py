"""Human-readable rejection and evidence documentation."""
from __future__ import annotations

from typing import Dict

from ..enums import RejectionReason

DESCRIPTIONS: Dict[RejectionReason, str] = {
    RejectionReason.DATA_NOT_ELIGIBLE: "Snapshot is not eligible for new strategy decisions.",
    RejectionReason.STALE_MARKET_DATA: "Market data is older than the configured freshness policy.",
    RejectionReason.M1_NOT_AVAILABLE: "No completed M1 candle is available.",
    RejectionReason.M5_NOT_AVAILABLE: "No completed M5 candle is available.",
    RejectionReason.INCOMPLETE_CANDLE: "An incomplete candle was offered as confirmation.",
    RejectionReason.INSUFFICIENT_HISTORY: "Not enough completed candles for the configured indicator windows.",
    RejectionReason.UNKNOWN_REGIME: "Regime could not be classified; UNKNOWN is never tradable.",
    RejectionReason.TREND_NOT_CONFIRMED: "Directional context is not established for this strategy.",
    RejectionReason.PULLBACK_NOT_CONFIRMED: "No validated pullback plus confirmation candle.",
    RejectionReason.BREAKOUT_NOT_CONFIRMED: "No completed close beyond the boundary plus buffer.",
    RejectionReason.FALSE_BREAKOUT: "The breach was a wick that closed back inside the range.",
    RejectionReason.RETEST_FAILED: "The retest did not hold the broken boundary.",
    RejectionReason.RANGE_NOT_CONFIRMED: "Range boundaries or rejection are not qualified.",
    RejectionReason.RANGE_INVALIDATED: "The range broke, narrowed or was overrun by trend.",
    RejectionReason.ENTRY_TOO_EXTENDED: "Entry candle or distance from value is excessive (chase risk).",
    RejectionReason.LOW_MOMENTUM: "Candle body, close location or opposing wick is insufficient.",
    RejectionReason.HIGH_VOLATILITY: "Unconfirmed abnormal volatility shock.",
    RejectionReason.LOW_VOLATILITY: "Volatility is too low for the intended structural setup.",
    RejectionReason.SPREAD_TOO_HIGH: "Spread exceeds the protected 20%-of-stop rule or the instrument cap.",
    RejectionReason.STOP_INVALID: "Stop is missing, misaligned, or structurally meaningless.",
    RejectionReason.TARGET_INVALID: "Target is missing, misaligned or on the wrong side of entry.",
    RejectionReason.RR_BELOW_MINIMUM: "Net-aware reward/risk is below 1:2.",
    RejectionReason.STRUCTURE_INVALIDATED: "The M5 structure supporting the thesis failed.",
    RejectionReason.DUPLICATE_SIGNAL: "This candle/geometry was already processed.",
    RejectionReason.CONFLICTING_SIGNAL: "A contradictory intention exists for the same symbol and candle.",
    RejectionReason.CANDIDATE_EXPIRED: "The watchlist setup expired before confirmation.",
    RejectionReason.RISK_REJECTED: "The downstream risk engine rejected the proposal.",
    RejectionReason.PORTFOLIO_CONSTRAINT: "Another candidate holds the single permitted position slot.",
    RejectionReason.QUALITY_BELOW_THRESHOLD: "Quality score is below the A/B eligibility threshold.",
    RejectionReason.REGIME_NOT_ELIGIBLE: "No strategy is enabled for this regime.",
    RejectionReason.INVALID_CANDLE: "Candle OHLC violates integrity rules.",
    RejectionReason.INVALID_METADATA: "Symbol metadata is missing, unversioned or inconsistent.",
    RejectionReason.PROVIDER_LIMITATION: "Required evidence is unavailable from the local provider.",
}

_CATEGORY: Dict[RejectionReason, str] = {}
for _reason in RejectionReason:
    if _reason.value in ("DATA_NOT_ELIGIBLE", "STALE_MARKET_DATA", "M1_NOT_AVAILABLE",
                         "M5_NOT_AVAILABLE", "INCOMPLETE_CANDLE", "INSUFFICIENT_HISTORY",
                         "INVALID_CANDLE", "INVALID_METADATA", "PROVIDER_LIMITATION"):
        _CATEGORY[_reason] = "DATA"
    elif _reason.value in ("SPREAD_TOO_HIGH", "HIGH_VOLATILITY", "LOW_VOLATILITY"):
        _CATEGORY[_reason] = "MARKET_CONDITION"
    elif _reason.value in ("RR_BELOW_MINIMUM", "STOP_INVALID", "TARGET_INVALID"):
        _CATEGORY[_reason] = "RISK_GEOMETRY"
    elif _reason.value in ("DUPLICATE_SIGNAL", "CONFLICTING_SIGNAL", "PORTFOLIO_CONSTRAINT",
                           "RISK_REJECTED", "CANDIDATE_EXPIRED"):
        _CATEGORY[_reason] = "PORTFOLIO"
    else:
        _CATEGORY[_reason] = "SETUP"


def describe(reason: RejectionReason) -> str:
    if not isinstance(reason, RejectionReason):
        raise ValueError("RejectionReason required")
    return DESCRIPTIONS.get(reason, reason.value)


def category(reason: RejectionReason) -> str:
    if not isinstance(reason, RejectionReason):
        raise ValueError("RejectionReason required")
    return _CATEGORY.get(reason, "SETUP")


__all__ = ["DESCRIPTIONS", "category", "describe"]
