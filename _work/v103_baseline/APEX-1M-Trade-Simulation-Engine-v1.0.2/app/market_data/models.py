"""Immutable, validated market-data contracts and strategy-facing snapshot."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import Enum
from typing import Optional, Tuple

from .clock import require_utc
from .validation import validate_candle_interval


class QualityState(str, Enum):
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    INCOMPLETE = "INCOMPLETE"
    STALE = "STALE"
    DATA_GAP = "DATA_GAP"
    INVALID = "INVALID"
    RECOVERY_REQUIRED = "RECOVERY_REQUIRED"


class CandleStatus(str, Enum):
    COMPLETE = "COMPLETE"
    INCOMPLETE = "INCOMPLETE"


class MarketMode(str, Enum):
    LIVE = "LIVE"
    REPLAY = "REPLAY"


def _decimal(value, name):
    if type(value) is not Decimal or not value.is_finite():
        raise ValueError(f"{name} must be a finite Decimal")


def _identity(value, name):
    if type(value) is not str or not value or value.strip() != value:
        raise ValueError(f"{name} must be a non-empty identifier without surrounding whitespace")


@dataclass(frozen=True)
class MarketTick:
    symbol: str
    bid: Decimal
    ask: Decimal
    source_timestamp: datetime
    source: str
    source_sequence: Optional[int] = None
    received_at: Optional[datetime] = None
    metadata_version: Optional[str] = None

    def __post_init__(self):
        _identity(self.symbol, "symbol")
        _identity(self.source, "source")
        _decimal(self.bid, "bid")
        _decimal(self.ask, "ask")
        if self.bid <= 0 or self.ask <= 0 or self.ask < self.bid:
            raise ValueError("INVALID_BID_ASK")
        require_utc(self.source_timestamp)
        if self.received_at is not None:
            require_utc(self.received_at)
        if self.source_sequence is not None and (type(self.source_sequence) is not int or self.source_sequence < 0):
            raise ValueError("INVALID_SEQUENCE")
        if self.metadata_version is not None:
            _identity(self.metadata_version, "metadata_version")

    @property
    def spread_price(self):
        return self.ask - self.bid


@dataclass(frozen=True)
class MarketCandle:
    symbol: str
    timeframe: str
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    start_time: datetime
    end_time: datetime
    source: str
    status: CandleStatus
    volume: Optional[Decimal] = None
    price_basis: str = "MID"
    source_provenance: Tuple[str, ...] = ()

    def __post_init__(self):
        _identity(self.symbol, "symbol")
        _identity(self.source, "source")
        provenance = tuple(self.source_provenance) or (self.source,)
        if any(type(source) is not str or not source or source.strip() != source for source in provenance):
            raise ValueError("invalid candle source provenance")
        if len(set(provenance)) != len(provenance):
            raise ValueError("duplicate candle source provenance")
        if self.source != "MIXED" and provenance != (self.source,):
            raise ValueError("candle source provenance does not match source")
        if self.source == "MIXED" and (not provenance or "MIXED" in provenance):
            raise ValueError("mixed candle requires concrete source provenance")
        object.__setattr__(self, "source_provenance", provenance)
        if not isinstance(self.status, CandleStatus):
            raise ValueError("invalid candle status")
        for name in ("open", "high", "low", "close"):
            _decimal(getattr(self, name), name)
        if min(self.open, self.high, self.low, self.close) <= 0:
            raise ValueError("invalid candle values")
        if self.high < max(self.open, self.close, self.low) or self.low > min(self.open, self.close, self.high):
            raise ValueError("invalid candle OHLC")
        interval = validate_candle_interval(self.start_time, self.end_time, self.timeframe)
        if not interval.valid:
            raise ValueError(interval.code)
        if self.price_basis not in ("BID", "ASK", "MID"):
            raise ValueError("invalid price basis")
        if self.volume is not None:
            _decimal(self.volume, "volume")
            if self.volume < 0:
                raise ValueError("invalid candle volume")


@dataclass(frozen=True)
class SymbolMetadata:
    broker_symbol: str
    canonical_symbol: str
    base_currency: str
    quote_currency: str
    profit_currency: str
    contract_size: Optional[Decimal]
    tick_size: Decimal
    tick_value: Optional[Decimal]
    digits: int
    volume_min: Decimal
    volume_max: Decimal
    volume_step: Decimal
    calculation_mode: str
    trading_status: str
    source: str
    effective_timestamp: datetime
    account_currency: Optional[str] = None
    version: str = "1"

    def __post_init__(self):
        for name in ("broker_symbol", "canonical_symbol", "base_currency", "quote_currency", "profit_currency", "calculation_mode", "trading_status", "source", "version"):
            _identity(getattr(self, name), name)
        if self.account_currency is not None:
            _identity(self.account_currency, "account_currency")
        for name in ("tick_size", "volume_min", "volume_max", "volume_step"):
            _decimal(getattr(self, name), name)
        if self.contract_size is not None:
            _decimal(self.contract_size, "contract_size")
        if self.tick_value is not None:
            _decimal(self.tick_value, "tick_value")
        if type(self.digits) is not int or not 0 <= self.digits <= 12:
            raise ValueError("invalid digits")
        if self.tick_size <= 0 or self.volume_min <= 0 or self.volume_max < self.volume_min or self.volume_step <= 0:
            raise ValueError("invalid metadata numeric field")
        if self.contract_size is not None and self.contract_size <= 0:
            raise ValueError("invalid contract size")
        if self.tick_value is not None and self.tick_value <= 0:
            raise ValueError("invalid tick value")
        require_utc(self.effective_timestamp)
        _, coefficient, exponent = self.tick_size.as_tuple()
        coefficient = list(coefficient)
        while coefficient and coefficient[-1] == 0:
            coefficient.pop()
            exponent += 1
        scale = max(0, -exponent)
        if scale > self.digits:
            raise ValueError("tick size exceeds digits precision")

    def validate_price(self, price):
        _decimal(price, "price")
        if (price / self.tick_size) % 1:
            raise ValueError("PRICE_MISALIGNED")

    def validate_volume(self, volume):
        _decimal(volume, "volume")
        if volume < self.volume_min or volume > self.volume_max or ((volume - self.volume_min) / self.volume_step) % 1:
            raise ValueError("VOLUME_MISALIGNED")

    def validate_valuation(self, contract_tick_value=None, tolerance=Decimal("0")):
        """When a caller supplies both applicable valuation paths, disagreement fails."""
        if contract_tick_value is None:
            return
        _decimal(contract_tick_value, "contract_tick_value")
        _decimal(tolerance, "tolerance")
        if tolerance < 0:
            raise ValueError("invalid tolerance")
        if self.tick_value is None:
            raise ValueError("tick valuation unavailable")
        if abs(self.tick_value - contract_tick_value) > tolerance:
            raise ValueError("valuation inconsistency")


_REASON_STATE = {
    "REJECTED_RECORDS": QualityState.DEGRADED,
    "MISSING_TICK": QualityState.INCOMPLETE,
    "MISSING_M1": QualityState.INCOMPLETE,
    "MISSING_M5": QualityState.INCOMPLETE,
    "STALE_TICK": QualityState.STALE,
    "STALE_M1": QualityState.STALE,
    "STALE_M5": QualityState.STALE,
    "TICK_GAP": QualityState.DATA_GAP,
    "M1_GAP": QualityState.DATA_GAP,
    "MISSING_METADATA": QualityState.INVALID,
    "SPREAD_REJECTED": QualityState.INVALID,
    "PRICE_MISALIGNED": QualityState.INVALID,
    "CANDLE_PRICE_MISALIGNED": QualityState.INVALID,
    "METADATA_NOT_EFFECTIVE": QualityState.INVALID,
    "METADATA_VERSION_MISMATCH": QualityState.INVALID,
    "FUTURE_TIMESTAMP": QualityState.INVALID,
    "INVALID_TIMESTAMP": QualityState.INVALID,
    "INVALID_CLOCK_SKEW": QualityState.INVALID,
    "INVALID_TICK": QualityState.INVALID,
    "SYMBOL_NOT_ENABLED": QualityState.INVALID,
    "OUT_OF_ORDER_TICK": QualityState.INVALID,
    "OUT_OF_ORDER_SEQUENCE": QualityState.INVALID,
    "DUPLICATE_TICK": QualityState.INVALID,
    "DUPLICATE_SEQUENCE": QualityState.INVALID,
    "DUPLICATE_CANDLE": QualityState.INVALID,
    "OUT_OF_ORDER_CANDLE": QualityState.INVALID,
    "OVERLAPPING_CANDLE": QualityState.INVALID,
    "MISALIGNED_CANDLE_START": QualityState.INVALID,
    "INVALID_CANDLE_INTERVAL": QualityState.INVALID,
    "RECOVERY_REQUIRED": QualityState.RECOVERY_REQUIRED,
}
_STATE_SEVERITY = {state: i for i, state in enumerate((
    QualityState.HEALTHY, QualityState.DEGRADED, QualityState.INCOMPLETE,
    QualityState.STALE, QualityState.DATA_GAP, QualityState.INVALID,
    QualityState.RECOVERY_REQUIRED,
))}


@dataclass(frozen=True)
class DataQuality:
    symbol: str
    state: QualityState
    reasons: Tuple[str, ...] = ()
    counters: Tuple[Tuple[str, int], ...] = ()

    def __post_init__(self):
        _identity(self.symbol, "symbol")
        if not isinstance(self.state, QualityState):
            raise ValueError("invalid quality state")
        reasons = tuple(self.reasons)
        counters = tuple(self.counters)
        if any(type(reason) is not str or not reason for reason in reasons):
            raise ValueError("invalid quality reason")
        if any(type(key) is not str or not key or type(value) is not int or value < 0 for key, value in counters):
            raise ValueError("invalid quality counter")
        if len({key for key, _ in counters}) != len(counters):
            raise ValueError("duplicate quality counter")
        object.__setattr__(self, "reasons", reasons)
        object.__setattr__(self, "counters", counters)
        inferred = [
            _REASON_STATE.get(reason, QualityState.INVALID)
            for reason in reasons
            if reason not in ("",)
        ]
        expected = max(inferred, key=_STATE_SEVERITY.get) if inferred else QualityState.HEALTHY
        if self.state != expected:
            raise ValueError("quality state does not match reason severity")


@dataclass(frozen=True)
class SpreadMetrics:
    price: Decimal
    ticks: Decimal
    points: Decimal
    state: str
    price_unit: str = "price units"
    ticks_unit: str = "ticks"
    points_unit: str = "broker points"

    def __post_init__(self):
        for name in ("price", "ticks", "points"):
            _decimal(getattr(self, name), name)
        if min(self.price, self.ticks, self.points) < 0:
            raise ValueError("spread values must be nonnegative")
        if self.state not in ("SPREAD_NORMAL", "SPREAD_WARNING", "SPREAD_REJECTED", "SPREAD_METADATA_UNAVAILABLE"):
            raise ValueError("invalid spread state")
        for unit in (self.price_unit, self.ticks_unit, self.points_unit):
            _identity(unit, "spread unit")

    @property
    def units(self):
        return (self.price_unit, self.ticks_unit, self.points_unit)


@dataclass(frozen=True)
class MarketSnapshot:
    symbol: str
    tick: Optional[MarketTick]
    m1: Optional[MarketCandle]
    m5: Optional[MarketCandle]
    metadata: Optional[SymbolMetadata]
    quality: DataQuality
    source: str
    snapshot_timestamp: datetime
    last_successful_update: Optional[datetime]
    rejections: Tuple[Tuple[str, int], ...] = ()
    gaps: Tuple[str, ...] = ()
    spread: Optional[SpreadMetrics] = None
    mode: MarketMode = MarketMode.LIVE
    source_provenance: Tuple[str, ...] = ()
    metadata_version: Optional[str] = None
    observation_metadata_version: Optional[str] = None
    clock_skew_seconds: int = 0
    require_m5: bool = False
    tick_stale_seconds: int = 30
    candle_stale_seconds: int = 180
    spread_warning_ticks: Decimal = Decimal("10")
    spread_reject_ticks: Decimal = Decimal("100")

    def __post_init__(self):
        _identity(self.symbol, "symbol")
        if self.tick is not None and not isinstance(self.tick, MarketTick):
            raise ValueError("SNAPSHOT_INVALID_TICK")
        for label, candle in (("M1", self.m1), ("M5", self.m5)):
            if candle is not None and not isinstance(candle, MarketCandle):
                raise ValueError(f"SNAPSHOT_INVALID_{label}")
        if self.metadata is not None and not isinstance(self.metadata, SymbolMetadata):
            raise ValueError("SNAPSHOT_INVALID_METADATA")
        if self.spread is not None and not isinstance(self.spread, SpreadMetrics):
            raise ValueError("SNAPSHOT_INVALID_SPREAD")
        if not isinstance(self.quality, DataQuality) or self.quality.symbol != self.symbol:
            raise ValueError("SNAPSHOT_QUALITY_SYMBOL_MISMATCH")
        if type(self.require_m5) is not bool:
            raise ValueError("SNAPSHOT_INVALID_TIMEFRAME_POLICY")
        if type(self.tick_stale_seconds) is not int or self.tick_stale_seconds <= 0:
            raise ValueError("SNAPSHOT_INVALID_TICK_FRESHNESS_POLICY")
        if type(self.candle_stale_seconds) is not int or self.candle_stale_seconds <= 0:
            raise ValueError("SNAPSHOT_INVALID_CANDLE_FRESHNESS_POLICY")
        for name in ("spread_warning_ticks", "spread_reject_ticks"):
            value = getattr(self, name)
            if type(value) is not Decimal or not value.is_finite() or value < 0:
                raise ValueError("SNAPSHOT_INVALID_SPREAD_POLICY")
        if self.spread_warning_ticks > self.spread_reject_ticks:
            raise ValueError("SNAPSHOT_INVALID_SPREAD_POLICY")
        if self.quality.state == QualityState.HEALTHY and (
            self.tick is None or self.metadata is None or self.m1 is None or (self.require_m5 and self.m5 is None)
        ):
            raise ValueError("HEALTHY_SNAPSHOT_MISSING_REQUIRED_COMPONENT")
        for label, component in (("tick", self.tick), ("M1", self.m1), ("M5", self.m5)):
            if component is not None and component.symbol != self.symbol:
                raise ValueError(f"SNAPSHOT_{label.upper()}_SYMBOL_MISMATCH")
        if self.metadata is not None and self.metadata.canonical_symbol != self.symbol:
            raise ValueError("SNAPSHOT_METADATA_SYMBOL_MISMATCH")
        if self.tick is not None and self.source != self.tick.source:
            raise ValueError("SNAPSHOT_SOURCE_MISMATCH")
        if self.tick is None and self.source != "NONE":
            raise ValueError("SNAPSHOT_SOURCE_WITHOUT_TICK")
        if not isinstance(self.mode, MarketMode):
            raise ValueError("invalid market mode")
        require_utc(self.snapshot_timestamp)
        if type(self.clock_skew_seconds) is not int or self.clock_skew_seconds < 0:
            raise ValueError("invalid snapshot clock skew")
        evaluation_limit = require_utc(self.snapshot_timestamp)
        if self.tick is not None and require_utc(self.tick.source_timestamp) > evaluation_limit:
            raise ValueError("SNAPSHOT_TICK_AFTER_EVALUATION")
        for label, candle, expected_timeframe in (("M1", self.m1, "M1"), ("M5", self.m5, "M5")):
            if candle is None:
                continue
            if candle.timeframe != expected_timeframe:
                raise ValueError(f"SNAPSHOT_{label}_TIMEFRAME_MISMATCH")
            if candle.status != CandleStatus.COMPLETE:
                raise ValueError(f"SNAPSHOT_{label}_INCOMPLETE")
            interval = validate_candle_interval(candle.start_time, candle.end_time, expected_timeframe)
            if not interval.valid:
                raise ValueError(f"SNAPSHOT_{label}_{interval.code}")
            if require_utc(candle.end_time) > evaluation_limit:
                raise ValueError(f"SNAPSHOT_{label}_AFTER_EVALUATION")
        if self.last_successful_update is not None:
            if require_utc(self.last_successful_update) > evaluation_limit:
                raise ValueError("SNAPSHOT_UPDATE_AFTER_EVALUATION")
        if self.metadata_version is not None and self.metadata is not None and self.metadata.version != self.metadata_version:
            raise ValueError("SNAPSHOT_METADATA_VERSION_MISMATCH")
        if self.metadata_version is not None:
            _identity(self.metadata_version, "metadata_version")
        if self.observation_metadata_version is not None:
            _identity(self.observation_metadata_version, "observation_metadata_version")
        if self.tick is not None and self.tick.metadata_version is not None and self.tick.metadata_version != self.observation_metadata_version:
            raise ValueError("SNAPSHOT_OBSERVATION_METADATA_VERSION_MISMATCH")
        if self.metadata is not None and require_utc(self.metadata.effective_timestamp) > evaluation_limit:
            raise ValueError("SNAPSHOT_FUTURE_METADATA")
        if self.metadata is not None:
            if self.tick is not None:
                self.metadata.validate_price(self.tick.bid)
                self.metadata.validate_price(self.tick.ask)
            for candle in (self.m1, self.m5):
                if candle is not None:
                    for price in (candle.open, candle.high, candle.low, candle.close):
                        self.metadata.validate_price(price)
        if self.spread is not None:
            unavailable = (
                self.tick is None or self.metadata is None
                or require_utc(self.tick.source_timestamp) < require_utc(self.metadata.effective_timestamp)
            )
            if unavailable:
                if self.spread.state != "SPREAD_METADATA_UNAVAILABLE" or any(
                    value != 0 for value in (self.spread.price, self.spread.ticks, self.spread.points)
                ):
                    raise ValueError("SNAPSHOT_SPREAD_MISMATCH")
            else:
                expected_ticks = self.tick.spread_price / self.metadata.tick_size
                expected_point = Decimal(1).scaleb(-self.metadata.digits)
                expected_points = self.tick.spread_price / expected_point
                expected_state = (
                    "SPREAD_REJECTED" if expected_ticks >= self.spread_reject_ticks else
                    "SPREAD_WARNING" if expected_ticks >= self.spread_warning_ticks else
                    "SPREAD_NORMAL"
                )
                if (self.spread.price != self.tick.spread_price
                        or self.spread.ticks != expected_ticks
                        or self.spread.points != expected_points
                        or self.spread.price_unit != self.metadata.quote_currency
                        or self.spread.state != expected_state):
                    raise ValueError("SNAPSHOT_SPREAD_MISMATCH")
            if (self.spread.state == "SPREAD_REJECTED") != ("SPREAD_REJECTED" in self.quality.reasons):
                raise ValueError("SNAPSHOT_SPREAD_QUALITY_MISMATCH")
        provenance = tuple(self.source_provenance)
        if any(type(source) is not str or not source or source.strip() != source for source in provenance):
            raise ValueError("invalid source provenance")
        if len(set(provenance)) != len(provenance):
            raise ValueError("duplicate source provenance")
        expected_sources = tuple(dict.fromkeys(
            [source for component in (self.tick, self.m1, self.m5) if component is not None
             for source in (component.source_provenance if isinstance(component, MarketCandle) else (component.source,))]
            + ([self.metadata.source] if self.metadata is not None else [])
        ))
        if set(provenance) != set(expected_sources):
            raise ValueError("SNAPSHOT_PROVENANCE_MISMATCH")
        object.__setattr__(self, "source_provenance", expected_sources)
        rejections = tuple(self.rejections)
        if any(type(key) is not str or not key or type(value) is not int or value < 0 for key, value in rejections):
            raise ValueError("invalid snapshot rejection count")
        if len({key for key, _ in rejections}) != len(rejections):
            raise ValueError("duplicate snapshot rejection counter")
        if dict(rejections) != dict(self.quality.counters):
            raise ValueError("SNAPSHOT_QUALITY_COUNTER_MISMATCH")
        gaps = tuple(self.gaps)
        if any(type(reason) is not str or reason not in ("TICK_GAP", "M1_GAP") for reason in gaps):
            raise ValueError("invalid snapshot gap")
        if len(set(gaps)) != len(gaps):
            raise ValueError("duplicate snapshot gap")
        quality_reasons = set(self.quality.reasons)
        missing_evidence = {
            "MISSING_TICK": self.tick is None,
            "MISSING_METADATA": self.metadata is None,
            "MISSING_M1": self.m1 is None,
            "MISSING_M5": self.require_m5 and self.m5 is None,
            "STALE_TICK": self.tick is not None and (evaluation_limit - require_utc(self.tick.source_timestamp)).total_seconds() > self.tick_stale_seconds,
            "STALE_M1": self.m1 is not None and (evaluation_limit - require_utc(self.m1.end_time)).total_seconds() > self.candle_stale_seconds,
            "STALE_M5": self.require_m5 and self.m5 is not None and (evaluation_limit - require_utc(self.m5.end_time)).total_seconds() > self.candle_stale_seconds,
        }
        if any((reason in quality_reasons) != expected for reason, expected in missing_evidence.items()):
            raise ValueError("SNAPSHOT_QUALITY_EVIDENCE_MISMATCH")
        if not set(gaps).issubset(quality_reasons):
            raise ValueError("SNAPSHOT_GAP_QUALITY_MISMATCH")
        quality_gaps = quality_reasons & {"TICK_GAP", "M1_GAP"}
        if quality_gaps != set(gaps):
            raise ValueError("SNAPSHOT_GAP_QUALITY_MISMATCH")
        rejected_count = dict(rejections).get("rejected", 0)
        if (rejected_count > 0) != ("REJECTED_RECORDS" in quality_reasons):
            raise ValueError("SNAPSHOT_REJECTION_QUALITY_MISMATCH")
        object.__setattr__(self, "rejections", rejections)
        object.__setattr__(self, "gaps", gaps)
        if self.quality.state == QualityState.HEALTHY:
            if (evaluation_limit - require_utc(self.tick.source_timestamp)).total_seconds() > self.tick_stale_seconds:
                raise ValueError("HEALTHY_SNAPSHOT_HAS_STALE_TICK")
            if (evaluation_limit - require_utc(self.m1.end_time)).total_seconds() > self.candle_stale_seconds:
                raise ValueError("HEALTHY_SNAPSHOT_HAS_STALE_M1")
            if self.require_m5 and (evaluation_limit - require_utc(self.m5.end_time)).total_seconds() > self.candle_stale_seconds:
                raise ValueError("HEALTHY_SNAPSHOT_HAS_STALE_M5")
            if self.spread is None:
                raise ValueError("HEALTHY_SNAPSHOT_MISSING_SPREAD")
            if self.spread.state in ("SPREAD_REJECTED", "SPREAD_METADATA_UNAVAILABLE"):
                raise ValueError("HEALTHY_SNAPSHOT_HAS_REJECTED_SPREAD")
            if gaps or rejected_count:
                raise ValueError("HEALTHY_SNAPSHOT_HAS_QUALITY_FAILURE")

    @property
    def tick_timestamp(self):
        return self.tick.source_timestamp if self.tick is not None else None

    @property
    def m1_observation_interval(self):
        return (self.m1.start_time, self.m1.end_time) if self.m1 is not None else None

    @property
    def m5_observation_interval(self):
        return (self.m5.start_time, self.m5.end_time) if self.m5 is not None else None

    @property
    def evaluation_timestamp(self):
        return self.snapshot_timestamp

    @property
    def strategy_eligible(self):
        """Only fully healthy snapshots may be used for new strategy decisions."""
        return (
            self.quality.state == QualityState.HEALTHY
            and self.tick is not None and self.metadata is not None and self.m1 is not None
            and (not self.require_m5 or self.m5 is not None)
            and self.spread is not None
            and not self.gaps and dict(self.rejections).get("rejected", 0) == 0
        )
