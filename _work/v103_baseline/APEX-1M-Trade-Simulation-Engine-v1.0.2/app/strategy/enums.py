"""Closed enumerations for the APEX-1M Strategy Engine (v1.0.0).

Every enumerator is a string value so that it persists and serialises stably in
replay reports, decision traces and (future) SQLite audit rows.
"""
from __future__ import annotations

from enum import Enum


class Regime(str, Enum):
    """Market regime classification. Independent of any entry strategy."""

    TREND_BULLISH = "TREND_BULLISH"
    TREND_BEARISH = "TREND_BEARISH"
    RANGE = "RANGE"
    BREAKOUT_SETUP = "BREAKOUT_SETUP"
    BREAKOUT_CONFIRMED = "BREAKOUT_CONFIRMED"
    HIGH_VOLATILITY = "HIGH_VOLATILITY"
    LOW_VOLATILITY = "LOW_VOLATILITY"
    TRANSITION = "TRANSITION"
    UNKNOWN = "UNKNOWN"


class VolatilityClass(str, Enum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    ELEVATED = "ELEVATED"
    ABNORMAL = "ABNORMAL"


class StrategyType(str, Enum):
    TREND_CONTINUATION = "TREND_CONTINUATION"
    MOMENTUM_CONTINUATION = "MOMENTUM_CONTINUATION"
    BREAKOUT = "BREAKOUT"
    BREAKOUT_RETEST = "BREAKOUT_RETEST"
    RANGE_REVERSAL = "RANGE_REVERSAL"


class Direction(str, Enum):
    BUY = "BUY"
    SELL = "SELL"

    @property
    def sign(self) -> int:
        return 1 if self is Direction.BUY else -1


class BreakoutEntryMode(str, Enum):
    """Two entry paths whose performance must be measured separately."""

    IMMEDIATE = "IMMEDIATE"
    RETEST = "RETEST"


class QualityGrade(str, Enum):
    A = "A"
    B = "B"
    C = "C"
    REJECTED = "REJECTED"


class CandidateStatus(str, Enum):
    """A discovered candidate is not an executed trade."""

    DISCOVERED = "DISCOVERED"
    QUALIFIED = "QUALIFIED"
    SELECTED = "SELECTED"
    NOT_SELECTED = "NOT_SELECTED"
    REJECTED = "REJECTED"


class WatchlistState(str, Enum):
    OBSERVING = "OBSERVING"
    SETUP_DETECTED = "SETUP_DETECTED"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    CONFIRMED = "CONFIRMED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    DUPLICATE = "DUPLICATE"


class Requirement(str, Enum):
    MANDATORY = "MANDATORY"
    OPTIONAL = "OPTIONAL"
    INFORMATIONAL = "INFORMATIONAL"


class EvidenceOutcome(str, Enum):
    PASSED = "PASSED"
    FAILED = "FAILED"
    NEUTRAL = "NEUTRAL"
    MISSING = "MISSING"          # evidence unavailable (e.g. no traded volume)
    NOT_APPLICABLE = "NOT_APPLICABLE"


class EvidenceStatus(str, Enum):
    """Scoring treatment of one evidence component."""

    PRESENT = "PRESENT"
    MISSING = "MISSING"
    INVALID = "INVALID"


class RejectionReason(str, Enum):
    """Structured rejection codes. Stable strings; never renumbered."""

    DATA_NOT_ELIGIBLE = "DATA_NOT_ELIGIBLE"
    STALE_MARKET_DATA = "STALE_MARKET_DATA"
    M1_NOT_AVAILABLE = "M1_NOT_AVAILABLE"
    M5_NOT_AVAILABLE = "M5_NOT_AVAILABLE"
    INCOMPLETE_CANDLE = "INCOMPLETE_CANDLE"
    INSUFFICIENT_HISTORY = "INSUFFICIENT_HISTORY"
    UNKNOWN_REGIME = "UNKNOWN_REGIME"
    TREND_NOT_CONFIRMED = "TREND_NOT_CONFIRMED"
    PULLBACK_NOT_CONFIRMED = "PULLBACK_NOT_CONFIRMED"
    BREAKOUT_NOT_CONFIRMED = "BREAKOUT_NOT_CONFIRMED"
    FALSE_BREAKOUT = "FALSE_BREAKOUT"
    RETEST_FAILED = "RETEST_FAILED"
    RANGE_NOT_CONFIRMED = "RANGE_NOT_CONFIRMED"
    RANGE_INVALIDATED = "RANGE_INVALIDATED"
    ENTRY_TOO_EXTENDED = "ENTRY_TOO_EXTENDED"
    LOW_MOMENTUM = "LOW_MOMENTUM"
    HIGH_VOLATILITY = "HIGH_VOLATILITY"
    LOW_VOLATILITY = "LOW_VOLATILITY"
    SPREAD_TOO_HIGH = "SPREAD_TOO_HIGH"
    STOP_INVALID = "STOP_INVALID"
    TARGET_INVALID = "TARGET_INVALID"
    RR_BELOW_MINIMUM = "RR_BELOW_MINIMUM"
    STRUCTURE_INVALIDATED = "STRUCTURE_INVALIDATED"
    DUPLICATE_SIGNAL = "DUPLICATE_SIGNAL"
    CONFLICTING_SIGNAL = "CONFLICTING_SIGNAL"
    CANDIDATE_EXPIRED = "CANDIDATE_EXPIRED"
    RISK_REJECTED = "RISK_REJECTED"
    PORTFOLIO_CONSTRAINT = "PORTFOLIO_CONSTRAINT"
    # Engine-internal additions (documented in STRATEGY_DECISION_CODES.md).
    QUALITY_BELOW_THRESHOLD = "QUALITY_BELOW_THRESHOLD"
    REGIME_NOT_ELIGIBLE = "REGIME_NOT_ELIGIBLE"
    INVALID_CANDLE = "INVALID_CANDLE"
    INVALID_METADATA = "INVALID_METADATA"
    PROVIDER_LIMITATION = "PROVIDER_LIMITATION"


class Session(str, Enum):
    """UTC session buckets used only for reporting (no trading authority)."""

    ASIA = "ASIA"
    LONDON = "LONDON"
    LONDON_NEWYORK = "LONDON_NEWYORK"
    NEWYORK = "NEWYORK"
    LATE = "LATE"

    @classmethod
    def of_hour(cls, hour: int) -> "Session":
        if not isinstance(hour, int) or not 0 <= hour <= 23:
            raise ValueError("hour must be an integer in [0, 23]")
        if hour < 7:
            return cls.ASIA
        if hour < 12:
            return cls.LONDON
        if hour < 16:
            return cls.LONDON_NEWYORK
        if hour < 21:
            return cls.NEWYORK
        return cls.LATE


class OutcomeResult(str, Enum):
    """Offline outcome of a proposed structure, measured on later M1 candles."""

    TARGET_FIRST = "TARGET_FIRST"
    STOP_FIRST = "STOP_FIRST"
    NEITHER = "NEITHER"
    BOTH_SAME_CANDLE = "BOTH_SAME_CANDLE"
    NOT_EVALUATED = "NOT_EVALUATED"
