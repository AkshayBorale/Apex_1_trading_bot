"""Closed vocabularies for the historical data pipeline.

The acceptance-gate ordering below is the single authority that prevents a
dataset from being silently promoted to a stronger status than it earned.
"""
from enum import Enum


class DatasetStatus(str, Enum):
    """Acquisition lifecycle.  Only VALIDATED clears every required check."""

    DISCOVERED = "DISCOVERED"
    DOWNLOAD_PENDING = "DOWNLOAD_PENDING"
    DOWNLOADED = "DOWNLOADED"
    VALIDATING = "VALIDATING"
    VALIDATED = "VALIDATED"
    REJECTED = "REJECTED"
    PARTIAL = "PARTIAL"
    MANUAL_EXPORT_REQUIRED = "MANUAL_EXPORT_REQUIRED"


class AcceptanceStatus(str, Enum):
    """Purpose-specific acceptance.  Ordered weakest to strongest."""

    REJECTED = "REJECTED"
    INCOMPLETE = "INCOMPLETE"
    VALIDATED_FOR_RESEARCH = "VALIDATED_FOR_RESEARCH"
    VALIDATED_FOR_BACKTEST = "VALIDATED_FOR_BACKTEST"
    VALIDATED_FOR_EXECUTION_COST_ANALYSIS = "VALIDATED_FOR_EXECUTION_COST_ANALYSIS"


ACCEPTANCE_RANK = {
    AcceptanceStatus.REJECTED: 0,
    AcceptanceStatus.INCOMPLETE: 1,
    AcceptanceStatus.VALIDATED_FOR_RESEARCH: 2,
    AcceptanceStatus.VALIDATED_FOR_BACKTEST: 3,
    AcceptanceStatus.VALIDATED_FOR_EXECUTION_COST_ANALYSIS: 4,
}


class MarketType(str, Enum):
    SPOT = "SPOT"
    CFD = "CFD"
    FUTURES = "FUTURES"
    EXCHANGE = "EXCHANGE"


class Timeframe(str, Enum):
    M1 = "M1"
    M5 = "M5"


class PriceBasis(str, Enum):
    BID = "BID"
    ASK = "ASK"
    MID = "MID"
    TRADES = "TRADES"


class VolumeType(str, Enum):
    """Volume semantics.  TICK is never reported as traded volume."""

    REAL = "REAL"
    TICK = "TICK"
    UNAVAILABLE = "UNAVAILABLE"


class SourceFormat(str, Enum):
    HISTDATA_ASCII_M1 = "HISTDATA_ASCII_M1"
    BINANCE_KLINES_CSV = "BINANCE_KLINES_CSV"
    DUKASCOPY_BI5_TICKS = "DUKASCOPY_BI5_TICKS"
    APEX_CANONICAL_CSV = "APEX_CANONICAL_CSV"


class CandleQuality(str, Enum):
    VALID = "VALID"
    QUARANTINED = "QUARANTINED"
    INVALID = "INVALID"
    INCOMPLETE = "INCOMPLETE"


class GapClass(str, Enum):
    """Why an interval is absent.  Closure is only claimed with a calendar."""

    EXPECTED_MARKET_CLOSURE = "EXPECTED_MARKET_CLOSURE"
    UNEXPLAINED_MISSING_DATA = "UNEXPLAINED_MISSING_DATA"
    UNKNOWN_CALENDAR = "UNKNOWN_CALENDAR"
    WEEKEND_CLOSURE = "WEEKEND_CLOSURE"


class OutlierClass(str, Enum):
    VALID_EXTREME_MOVE = "VALID_EXTREME_MOVE"
    SUSPECTED_BAD_DATA = "SUSPECTED_BAD_DATA"
    UNVERIFIED_OUTLIER = "UNVERIFIED_OUTLIER"
    INVALID_CANDLE = "INVALID_CANDLE"


class AggregationPolicy(str, Enum):
    """What to do when an M5 window is not backed by five M1 minutes."""

    EXCLUDE_INCOMPLETE = "EXCLUDE_INCOMPLETE"
    MARK_INCOMPLETE = "MARK_INCOMPLETE"


class ProviderRole(str, Enum):
    PRIMARY = "PRIMARY"
    SECONDARY = "SECONDARY"
    COMPARISON_ONLY = "COMPARISON_ONLY"


class Suitability(str, Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
