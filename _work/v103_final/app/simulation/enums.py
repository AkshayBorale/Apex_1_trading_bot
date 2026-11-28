"""Closed enumerations for the offline Trade Simulation Engine v1.0.1."""
from __future__ import annotations

from enum import Enum


class PriceBasis(str, Enum):
    BID = "BID"
    ASK = "ASK"
    MID = "MID"


class ApprovalOrigin(str, Enum):
    """Where an approval came from; operational authority is never implied."""

    OPERATIONAL_FOUNDATION = "OPERATIONAL_FOUNDATION"
    RESEARCH_SYNTHETIC = "RESEARCH_SYNTHETIC"


class GapClassification(str, Enum):
    """Classification of a missing or incomplete M1 observation interval.

    A market closure is only reported when a trusted, explicit calendar says
    so.  The engine never invents a calendar, assumes a closure, or silently
    treats missing candles as normal market closure.
    """

    INTERNAL_DATA_GAP = "INTERNAL_DATA_GAP"
    KNOWN_MARKET_CLOSURE = "KNOWN_MARKET_CLOSURE"
    INCOMPLETE_FUTURE_COVERAGE = "INCOMPLETE_FUTURE_COVERAGE"
    UNKNOWN_INTERVAL = "UNKNOWN_INTERVAL"


class DataBasis(str, Enum):
    BID_ASK = "BID_ASK"
    MID_ONLY = "MID_ONLY"


class CostStatus(str, Enum):
    AVAILABLE = "AVAILABLE"
    UNAVAILABLE = "UNAVAILABLE"


class CostTier(str, Enum):
    GROSS = "GROSS"
    SPREAD_ADJUSTED = "SPREAD_ADJUSTED"
    FULLY_ADJUSTED = "FULLY_ADJUSTED"


class EventType(str, Enum):
    SIGNAL_RECEIVED = "SIGNAL_RECEIVED"
    SIGNAL_REJECTED = "SIGNAL_REJECTED"
    SIGNAL_EXPIRED = "SIGNAL_EXPIRED"
    ENTRY = "ENTRY"
    EXIT_STOP = "EXIT_STOP"
    EXIT_TARGET = "EXIT_TARGET"
    EXIT_EXPIRY = "EXIT_EXPIRY"
    EXIT_END_OF_DATA = "EXIT_END_OF_DATA"
    EXIT_DATA_GAP = "EXIT_DATA_GAP"


class TradeResult(str, Enum):
    TARGET = "TARGET"
    STOP = "STOP"
    EXPIRY = "EXPIRY"
    OPEN = "OPEN"
    TARGET_GAP = "TARGET_GAP"
    STOP_GAP = "STOP_GAP"
    DATA_GAP = "DATA_GAP"

    @property
    def resolved(self) -> bool:
        return self not in (TradeResult.OPEN, TradeResult.DATA_GAP)


class RejectionCode(str, Enum):
    INVALID_SIGNAL = "INVALID_SIGNAL"
    DUPLICATE_SIGNAL = "DUPLICATE_SIGNAL"
    UNSUPPORTED_VERSION = "UNSUPPORTED_VERSION"
    STALE_SIGNAL = "STALE_SIGNAL"
    UNKNOWN_SYMBOL = "UNKNOWN_SYMBOL"
    METADATA_MISMATCH = "METADATA_MISMATCH"
    NO_FORWARD_DATA = "NO_FORWARD_DATA"
    INVALID_MARKET_DATA = "INVALID_MARKET_DATA"
    RISK_APPROVAL_UNAVAILABLE = "RISK_APPROVAL_UNAVAILABLE"
    RISK_APPROVAL_MISMATCH = "RISK_APPROVAL_MISMATCH"
    RISK_APPROVAL_EQUITY_MISMATCH = "RISK_APPROVAL_EQUITY_MISMATCH"
    RISK_REJECTED = "RISK_REJECTED"
    STALE_RISK_APPROVAL = "STALE_RISK_APPROVAL"
    RISK_EXCEEDS_LIMIT = "RISK_EXCEEDS_LIMIT"
    MIN_LOT_OVERFLOW = "MIN_LOT_OVERFLOW"
    INVALID_VOLUME = "INVALID_VOLUME"
    METADATA_INCOMPLETE = "METADATA_INCOMPLETE"
    SPREAD_UNAVAILABLE = "SPREAD_UNAVAILABLE"
    SPREAD_GUARD_FAILED = "SPREAD_GUARD_FAILED"
    RR_BELOW_MINIMUM = "RR_BELOW_MINIMUM"
    POSITION_ALREADY_OPEN = "POSITION_ALREADY_OPEN"
    DAILY_TRADE_LIMIT = "DAILY_TRADE_LIMIT"
    DAILY_DRAWDOWN_LOCK = "DAILY_DRAWDOWN_LOCK"
    LOSS_STREAK_COOLDOWN = "LOSS_STREAK_COOLDOWN"
    SIGNAL_EXPIRED = "SIGNAL_EXPIRED"


__all__ = [
    "ApprovalOrigin", "CostStatus", "CostTier", "DataBasis", "EventType",
    "GapClassification", "PriceBasis", "RejectionCode", "TradeResult",
]
