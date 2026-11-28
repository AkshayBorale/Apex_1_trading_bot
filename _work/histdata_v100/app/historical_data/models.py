"""Typed, immutable contracts for the historical data pipeline.

Prices are ``Decimal`` throughout; a binary float never enters the canonical
record.  Optional fields stay ``None`` when the provider does not supply them,
so an absent spread or volume can never be mistaken for an observed zero.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional, Tuple

from .enums import (
    ACCEPTANCE_RANK,
    AcceptanceStatus,
    CandleQuality,
    DatasetStatus,
    GapClass,
    MarketType,
    PriceBasis,
    ProviderRole,
    SourceFormat,
    Suitability,
    Timeframe,
    VolumeType,
)
from .exceptions import ManifestError


def require_identifier(value, name):
    if type(value) is not str or not value or value.strip() != value:
        raise ValueError(f"{name} must be a non-empty identifier without surrounding whitespace")
    return value


def require_utc(value, name):
    if not isinstance(value, datetime):
        raise ValueError(f"{name} must be a datetime")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware; naive timestamps are never assumed to be UTC")
    return value.astimezone(timezone.utc)


def optional_decimal(value, name):
    if value is None:
        return None
    if type(value) is not Decimal or not value.is_finite():
        raise ValueError(f"{name} must be a finite Decimal or None")
    return value


@dataclass(frozen=True)
class ProviderSpec:
    """Static, documented facts about one provider/instrument combination."""

    provider_id: str
    provider_name: str
    canonical_symbol: str
    source_symbol: str
    market_type: MarketType
    quote_currency: str
    timeframes: Tuple[Timeframe, ...]
    source_format: SourceFormat
    timezone_name: str
    has_bid_ask: bool
    has_spread: bool
    volume_type: VolumeType
    price_basis: PriceBasis
    update_frequency: str
    cost: str
    registration_required: bool
    license: str
    suitability: Suitability
    role: ProviderRole
    access_method: str
    documentation_url: str
    download_url_template: str
    documented_coverage_note: str
    limitations: str
    verified_on: str
    instrument_note: str = ""

    def __post_init__(self):
        for name in ("provider_id", "provider_name", "canonical_symbol", "source_symbol",
                     "quote_currency", "timezone_name", "update_frequency", "cost",
                     "license", "access_method", "documentation_url", "download_url_template",
                     "documented_coverage_note", "limitations", "verified_on"):
            require_identifier(getattr(self, name), name)
        if type(self.instrument_note) is not str:
            raise ValueError("instrument_note must be a string")
        for name, enum_type in (("market_type", MarketType), ("source_format", SourceFormat),
                                ("volume_type", VolumeType), ("price_basis", PriceBasis),
                                ("suitability", Suitability), ("role", ProviderRole)):
            if not isinstance(getattr(self, name), enum_type):
                raise ValueError(f"{name} must be a {enum_type.__name__}")
        if type(self.has_bid_ask) is not bool or type(self.has_spread) is not bool:
            raise ValueError("bid/ask and spread flags must be bool")
        if type(self.registration_required) is not bool:
            raise ValueError("registration_required must be bool")
        if self.has_spread and not self.has_bid_ask:
            raise ValueError("a documented spread requires bid/ask quotes")
        if self.volume_type is VolumeType.REAL and self.market_type is MarketType.CFD:
            raise ValueError("a CFD feed cannot claim exchange real volume")
        frames = tuple(self.timeframes)
        if not frames or any(not isinstance(frame, Timeframe) for frame in frames):
            raise ValueError("timeframes must be a non-empty tuple of Timeframe")
        object.__setattr__(self, "timeframes", frames)

    @property
    def key(self):
        return (self.provider_id, self.source_symbol, self.canonical_symbol)

    def supports(self, timeframe):
        return timeframe in self.timeframes


@dataclass(frozen=True)
class CandleRecord:
    """One canonical candle, independent of the source provider."""

    symbol: str
    source_symbol: str
    provider: str
    market_type: MarketType
    timeframe: Timeframe
    timestamp_utc: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    source_file: str
    source_row: int
    quality_status: CandleQuality = CandleQuality.VALID
    tick_volume: Optional[int] = None
    real_volume: Optional[Decimal] = None
    quote_volume: Optional[Decimal] = None
    taker_buy_base_volume: Optional[Decimal] = None
    taker_buy_quote_volume: Optional[Decimal] = None
    bid: Optional[Decimal] = None
    ask: Optional[Decimal] = None
    spread: Optional[Decimal] = None
    price_basis: PriceBasis = PriceBasis.MID
    spread_unit: str = "unavailable"

    def __post_init__(self):
        for name in ("symbol", "source_symbol", "provider", "source_file"):
            require_identifier(getattr(self, name), name)
        if not isinstance(self.market_type, MarketType):
            raise ValueError("market_type must be a MarketType")
        if not isinstance(self.timeframe, Timeframe):
            raise ValueError("timeframe must be a Timeframe")
        if not isinstance(self.quality_status, CandleQuality):
            raise ValueError("quality_status must be a CandleQuality")
        if not isinstance(self.price_basis, PriceBasis):
            raise ValueError("price_basis must be a PriceBasis")
        if type(self.source_row) is not int or self.source_row < 1:
            raise ValueError("source_row must be a positive one-based integer")
        object.__setattr__(self, "timestamp_utc", require_utc(self.timestamp_utc, "timestamp_utc"))
        for name in ("open", "high", "low", "close", "bid", "ask", "spread"):
            optional_decimal(getattr(self, name), name)
        if self.bid is not None and self.bid <= 0:
            raise ValueError("bid must be positive when supplied")
        if self.ask is not None and self.ask <= 0:
            raise ValueError("ask must be positive when supplied")
        if self.bid is not None and self.ask is not None and self.ask < self.bid:
            raise ValueError("crossed quote: ask below bid")
        if self.spread is not None and self.spread < 0:
            raise ValueError("spread must be nonnegative when supplied")
        # tick_volume is a count of updates; real_volume is a traded quantity.
        # Exchange quantities are fractional, so truncating them to an int would
        # destroy source precision and is rejected here rather than performed.
        if self.tick_volume is not None and (type(self.tick_volume) is not int or self.tick_volume < 0):
            raise ValueError("tick_volume must be a nonnegative int or None")
        if self.real_volume is not None and (
                type(self.real_volume) is not Decimal or not self.real_volume.is_finite() or self.real_volume < 0):
            raise ValueError("real_volume must be a nonnegative finite Decimal or None")
        for name in ("quote_volume", "taker_buy_base_volume", "taker_buy_quote_volume"):
            value = getattr(self, name)
            if value is not None and (
                    type(value) is not Decimal or not value.is_finite() or value < 0):
                raise ValueError(f"{name} must be a nonnegative finite Decimal or None")
        if type(self.spread_unit) is not str or not self.spread_unit:
            raise ValueError("spread_unit must be a non-empty label")

    @property
    def interval_end_utc(self):
        from datetime import timedelta
        minutes = 1 if self.timeframe is Timeframe.M1 else 5
        return self.timestamp_utc + timedelta(minutes=minutes)

    def volume_value(self):
        """The single volume this record carries, never labelled beyond its type."""
        return self.real_volume if self.real_volume is not None else self.tick_volume


@dataclass(frozen=True)
class GapRecord:
    """A contiguous run of absent expected minutes."""

    start_utc: datetime
    end_utc: datetime
    missing_minutes: int
    classification: GapClass
    calendar_name: str
    session_label: str = "UNSPECIFIED"

    def __post_init__(self):
        object.__setattr__(self, "start_utc", require_utc(self.start_utc, "start_utc"))
        object.__setattr__(self, "end_utc", require_utc(self.end_utc, "end_utc"))
        if self.end_utc <= self.start_utc:
            raise ValueError("gap end must follow gap start")
        if type(self.missing_minutes) is not int or self.missing_minutes < 1:
            raise ValueError("missing_minutes must be a positive integer")
        if not isinstance(self.classification, GapClass):
            raise ValueError("classification must be a GapClass")
        require_identifier(self.calendar_name, "calendar_name")

    @property
    def duration_minutes(self):
        return int((self.end_utc - self.start_utc).total_seconds() // 60)


@dataclass(frozen=True)
class SupportCandle:
    """An aggregated M5 candle plus its M1 lineage."""

    candle: CandleRecord
    complete: bool
    present_minutes: int
    lineage_timestamps: Tuple[datetime, ...]
    lineage_source_rows: Tuple[int, ...]
    status_basis: str

    def __post_init__(self):
        if not isinstance(self.candle, CandleRecord):
            raise ValueError("candle must be a CandleRecord")
        if self.candle.timeframe is not Timeframe.M5:
            raise ValueError("support candle must be M5")
        if type(self.complete) is not bool:
            raise ValueError("complete must be bool")
        if type(self.present_minutes) is not int or not 0 <= self.present_minutes <= 5:
            raise ValueError("present_minutes must be within 0..5")
        if self.complete != (self.present_minutes == 5):
            raise ValueError("completeness must follow from the present minutes")
        object.__setattr__(self, "lineage_timestamps",
                           tuple(require_utc(value, "lineage_timestamp") for value in self.lineage_timestamps))
        object.__setattr__(self, "lineage_source_rows", tuple(self.lineage_source_rows))


@dataclass(frozen=True)
class ValidationSummary:
    """Observed counts from one validation pass; no value is ever estimated."""

    total_rows: int
    valid_rows: int
    rejected_rows: int
    duplicate_rows: int
    conflicting_duplicate_rows: int
    out_of_order_rows: int
    invalid_ohlc_rows: int
    codes: Tuple[Tuple[str, int], ...] = ()
    outlier_counts: Tuple[Tuple[str, int], ...] = ()

    def __post_init__(self):
        for name in ("total_rows", "valid_rows", "rejected_rows", "duplicate_rows",
                     "conflicting_duplicate_rows", "out_of_order_rows", "invalid_ohlc_rows"):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{name} must be a nonnegative integer")
        object.__setattr__(self, "codes", tuple(self.codes))
        object.__setattr__(self, "outlier_counts", tuple(self.outlier_counts))

    def code_count(self, code):
        return dict(self.codes).get(code, 0)


@dataclass(frozen=True)
class ObservedCoverage:
    """Earliest and latest timestamps actually present in a dataset."""

    start_utc: datetime
    end_utc: datetime
    row_count: int

    def __post_init__(self):
        object.__setattr__(self, "start_utc", require_utc(self.start_utc, "start_utc"))
        object.__setattr__(self, "end_utc", require_utc(self.end_utc, "end_utc"))
        if self.end_utc < self.start_utc:
            raise ValueError("end must not precede start")
        if type(self.row_count) is not int or self.row_count < 0:
            raise ValueError("row_count must be a nonnegative integer")


@dataclass(frozen=True)
class DatasetManifest:
    """Machine-readable provenance and quality manifest for one dataset."""

    dataset_id: str
    symbol: str
    source_symbol: str
    provider: str
    market_type: MarketType
    timeframe: Timeframe
    start_time_utc: datetime
    end_time_utc: datetime
    timezone_source: str
    download_date_utc: datetime
    source_url: str
    license: str
    raw_filename: str
    raw_sha256: str
    normalized_filename: str
    normalized_sha256: str
    total_rows: int
    valid_rows: int
    rejected_rows: int
    duplicate_rows: int
    missing_intervals: int
    spread_available: bool
    volume_type: VolumeType
    validation_status: DatasetStatus
    acceptance_status: AcceptanceStatus
    acceptance_reasons: Tuple[str, ...] = ()
    warnings: Tuple[str, ...] = ()
    max_gap_minutes: int = 0
    unexplained_missing_minutes: int = 0
    expected_market_closure_minutes: int = 0
    unverified_closure_minutes: int = 0
    expected_minutes_in_range: int = 0
    records_per_minute_check: str = ""
    aggregation_policy: str = ""
    m5_rows: int = 0
    m5_complete_rows: int = 0
    m5_incomplete_rows: int = 0
    price_basis: str = ""
    spread_unit: str = "unavailable"
    observed_real_volume: bool = False
    observed_tick_volume: bool = False
    raw_bytes: int = 0
    normalized_bytes: int = 0
    source_files: Tuple[str, ...] = ()
    pipeline_version: str = ""
    notes: Tuple[str, ...] = ()

    def __post_init__(self):
        for name in ("dataset_id", "symbol", "source_symbol", "provider", "timezone_source",
                     "source_url", "license", "raw_filename", "raw_sha256",
                     "normalized_filename", "normalized_sha256"):
            require_identifier(getattr(self, name), name)
        for name in ("raw_sha256", "normalized_sha256"):
            value = getattr(self, name)
            if len(value) != 64 or any(character not in "0123456789abcdef" for character in value):
                raise ManifestError(f"{name} must be a lowercase hex SHA-256 digests")
        object.__setattr__(self, "start_time_utc", require_utc(self.start_time_utc, "start_time_utc"))
        object.__setattr__(self, "end_time_utc", require_utc(self.end_time_utc, "end_time_utc"))
        object.__setattr__(self, "download_date_utc", require_utc(self.download_date_utc, "download_date_utc"))
        if not isinstance(self.market_type, MarketType) or not isinstance(self.timeframe, Timeframe):
            raise ValueError("market_type and timeframe must be enums")
        if not isinstance(self.volume_type, VolumeType):
            raise ValueError("volume_type must be a VolumeType")
        if not isinstance(self.validation_status, DatasetStatus):
            raise ValueError("validation_status must be a DatasetStatus")
        if not isinstance(self.acceptance_status, AcceptanceStatus):
            raise ValueError("acceptance_status must be an AcceptanceStatus")
        if type(self.spread_available) is not bool:
            raise ValueError("spread_available must be bool")
        if self.spread_available and self.spread_unit == "unavailable":
            raise ValueError("an available spread requires a documented unit")
        for name in ("total_rows", "valid_rows", "rejected_rows", "duplicate_rows",
                     "missing_intervals", "max_gap_minutes", "unexplained_missing_minutes",
                     "expected_market_closure_minutes", "unverified_closure_minutes",
                     "expected_minutes_in_range",
                     "m5_rows", "m5_complete_rows", "m5_incomplete_rows",
                     "raw_bytes", "normalized_bytes"):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{name} must be a nonnegative integer")
        if self.valid_rows + self.rejected_rows != self.total_rows:
            raise ManifestError("valid + rejected rows must equal total rows")
        if self.m5_complete_rows + self.m5_incomplete_rows != self.m5_rows:
            raise ManifestError("M5 completeness counts must sum to the M5 row count")
        if self.end_time_utc < self.start_time_utc:
            raise ManifestError("end_time_utc must not precede start_time_utc")
        if self.acceptance_status in (AcceptanceStatus.VALIDATED_FOR_EXECUTION_COST_ANALYSIS,):
            if not self.spread_available:
                raise ManifestError("execution-cost acceptance requires observed spread data")
        if ACCEPTANCE_RANK[self.acceptance_status] >= ACCEPTANCE_RANK[AcceptanceStatus.VALIDATED_FOR_BACKTEST]:
            if self.validation_status is not DatasetStatus.VALIDATED:
                raise ManifestError("a backtest-grade dataset must carry DATASET status VALIDATED")
        object.__setattr__(self, "acceptance_reasons", tuple(self.acceptance_reasons))
        object.__setattr__(self, "warnings", tuple(self.warnings))
        object.__setattr__(self, "source_files", tuple(self.source_files))
        object.__setattr__(self, "notes", tuple(self.notes))

    def to_dict(self):
        return {
            "dataset_id": self.dataset_id,
            "symbol": self.symbol,
            "source_symbol": self.source_symbol,
            "provider": self.provider,
            "market_type": self.market_type.value,
            "timeframe": self.timeframe.value,
            "start_time_utc": self.start_time_utc.isoformat().replace("+00:00", "Z"),
            "end_time_utc": self.end_time_utc.isoformat().replace("+00:00", "Z"),
            "timezone_source": self.timezone_source,
            "download_date_utc": self.download_date_utc.isoformat().replace("+00:00", "Z"),
            "source_url": self.source_url,
            "license": self.license,
            "raw_filename": self.raw_filename,
            "raw_sha256": self.raw_sha256,
            "normalized_filename": self.normalized_filename,
            "normalized_sha256": self.normalized_sha256,
            "total_rows": self.total_rows,
            "valid_rows": self.valid_rows,
            "rejected_rows": self.rejected_rows,
            "duplicate_rows": self.duplicate_rows,
            "missing_intervals": self.missing_intervals,
            "spread_available": self.spread_available,
            "spread_unit": self.spread_unit,
            "volume_type": self.volume_type.value,
            "validation_status": self.validation_status.value,
            "acceptance_status": self.acceptance_status.value,
            "acceptance_reasons": list(self.acceptance_reasons),
            "warnings": list(self.warnings),
            "max_gap_minutes": self.max_gap_minutes,
            "unexplained_missing_minutes": self.unexplained_missing_minutes,
            "expected_market_closure_minutes": self.expected_market_closure_minutes,
            "unverified_closure_minutes": self.unverified_closure_minutes,
            "expected_minutes_in_range": self.expected_minutes_in_range,
            "records_per_minute_check": self.records_per_minute_check,
            "aggregation_policy": self.aggregation_policy,
            "m5_rows": self.m5_rows,
            "m5_complete_rows": self.m5_complete_rows,
            "m5_incomplete_rows": self.m5_incomplete_rows,
            "price_basis": self.price_basis,
            "observed_real_volume": self.observed_real_volume,
            "observed_tick_volume": self.observed_tick_volume,
            "raw_bytes": self.raw_bytes,
            "normalized_bytes": self.normalized_bytes,
            "source_files": list(self.source_files),
            "pipeline_version": self.pipeline_version,
            "notes": list(self.notes),
        }


@dataclass(frozen=True)
class DownloadRecord:
    """One observed download attempt, successful or not."""

    url: str
    destination: str
    status: str
    bytes_written: int = 0
    sha256: str = ""
    attempts: int = 0
    detail: str = ""
    started_utc: Optional[datetime] = None

    def __post_init__(self):
        for name in ("url", "destination", "status"):
            require_identifier(getattr(self, name), name)
        if self.sha256 and len(self.sha256) != 64:
            raise ValueError("sha256 must be a full hex digest when present")
        if type(self.bytes_written) is not int or self.bytes_written < 0:
            raise ValueError("bytes_written must be a nonnegative integer")
        if type(self.attempts) is not int or self.attempts < 0:
            raise ValueError("attempts must be a nonnegative integer")
        if self.started_utc is not None:
            object.__setattr__(self, "started_utc", require_utc(self.started_utc, "started_utc"))


@dataclass(frozen=True)
class FileInspection:
    """Structural facts observed by reading a raw file, not assumed."""

    path: str
    size_bytes: int
    encoding: str
    delimiter: str
    has_header: bool
    columns: Tuple[str, ...]
    data_rows: int
    malformed_rows: Tuple[int, ...] = ()
    inconsistent_width_rows: Tuple[int, ...] = ()
    blank_rows: int = 0

    def __post_init__(self):
        require_identifier(self.path, "path")
        if type(self.size_bytes) is not int or self.size_bytes < 0:
            raise ValueError("size_bytes must be a nonnegative integer")
        for name in ("encoding", "delimiter"):
            require_identifier(getattr(self, name), name)
        if type(self.has_header) is not bool:
            raise ValueError("has_header must be bool")
        if type(self.data_rows) is not int or self.data_rows < 0:
            raise ValueError("data_rows must be a nonnegative integer")
        object.__setattr__(self, "columns", tuple(self.columns))
        object.__setattr__(self, "malformed_rows", tuple(self.malformed_rows))
        object.__setattr__(self, "inconsistent_width_rows", tuple(self.inconsistent_width_rows))
        if type(self.blank_rows) is not int or self.blank_rows < 0:
            raise ValueError("blank_rows must be a nonnegative integer")
