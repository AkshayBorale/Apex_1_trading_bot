"""Validation engine: file, timestamp, OHLC, duplicate, outlier, volume, spread.

The engine never corrects data.  It classifies each observation and returns the
evidence, so invalid candles are quarantined rather than silently repaired.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional, Tuple

from .enums import CandleQuality, OutlierClass
from .models import CandleRecord


@dataclass(frozen=True)
class ValidationPolicy:
    """Thresholds are explicit; nothing is inferred from the data itself."""

    as_of_utc: datetime
    expected_interval_minutes: int = 1
    max_decimal_places: int = 8
    extreme_jump_ratio: Decimal = Decimal("0.05")
    outlier_atr_multiple: Decimal = Decimal("8")
    min_range_for_outlier_check: Decimal = Decimal("0")

    def __post_init__(self):
        if not isinstance(self.as_of_utc, datetime):
            raise ValueError("as_of_utc must be a datetime")
        if self.as_of_utc.tzinfo is None:
            raise ValueError("as_of_utc must be timezone-aware")
        object.__setattr__(self, "as_of_utc", self.as_of_utc.astimezone(timezone.utc))
        if type(self.expected_interval_minutes) is not int or self.expected_interval_minutes < 1:
            raise ValueError("expected_interval_minutes must be a positive int")
        if type(self.max_decimal_places) is not int or not 0 <= self.max_decimal_places <= 12:
            raise ValueError("max_decimal_places must be 0..12")
        for name in ("extreme_jump_ratio", "outlier_atr_multiple", "min_range_for_outlier_check"):
            value = getattr(self, name)
            if type(value) is not Decimal or not value.is_finite() or value < 0:
                raise ValueError(f"{name} must be a finite nonnegative Decimal")


@dataclass(frozen=True)
class QuarantineRecord:
    """One observation excluded from the validated set, with explicit evidence."""

    record: CandleRecord
    reason: str
    detail: str

    def __post_init__(self):
        if not isinstance(self.record, CandleRecord):
            raise ValueError("record must be a CandleRecord")
        if type(self.reason) is not str or not self.reason:
            raise ValueError("reason is required")


@dataclass(frozen=True)
class OutlierObservation:
    timestamp_utc: datetime
    classification: OutlierClass
    detail: str


@dataclass(frozen=True)
class ValidationOutcome:
    """Deterministic result of one validation pass over one dataset."""

    valid: Tuple[CandleRecord, ...]
    quarantined: Tuple[QuarantineRecord, ...]
    outliers: Tuple[OutlierObservation, ...]
    total_rows: int
    duplicate_rows: int
    conflicting_duplicate_rows: int
    out_of_order_rows: int
    invalid_ohlc_rows: int
    invalid_timestamp_rows: int
    future_rows: int
    codes: Tuple[Tuple[str, int], ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "valid", tuple(self.valid))
        object.__setattr__(self, "quarantined", tuple(self.quarantined))
        object.__setattr__(self, "outliers", tuple(self.outliers))
        object.__setattr__(self, "codes", tuple(self.codes))
        if len(self.valid) + len(self.quarantined) != self.total_rows - self.duplicate_rows:
            raise ValueError("valid + quarantined must equal accepted source rows")

    @property
    def rejected_rows(self):
        return len(self.quarantined)

    @property
    def valid_rows(self):
        return len(self.valid)

    def outlier_counts(self):
        counts = {}
        for observation in self.outliers:
            counts[observation.classification.value] = counts.get(observation.classification.value, 0) + 1
        return tuple(sorted(counts.items()))


def ohlc_codes(record):
    """Return every OHLC rule the candle violates, in a stable order."""
    codes = []
    prices = {"open": record.open, "high": record.high, "low": record.low, "close": record.close}
    for name in ("open", "high", "low", "close"):
        value = prices[name]
        if value is None:
            codes.append(f"MISSING_{name.upper()}")
        elif value <= 0:
            codes.append(f"NON_POSITIVE_{name.upper()}")
        elif not value.is_finite():
            codes.append(f"NON_FINITE_{name.upper()}")
        elif abs(value.as_tuple().exponent) > 12:
            codes.append(f"EXCESS_PRECISION_{name.upper()}")
    if codes:
        return tuple(codes)
    if record.high < record.low:
        codes.append("HIGH_BELOW_LOW")
    if record.high < max(record.open, record.close):
        codes.append("HIGH_BELOW_OPEN_OR_CLOSE")
    if record.low > min(record.open, record.close):
        codes.append("LOW_ABOVE_OPEN_OR_CLOSE")
    return tuple(codes)


def validate_ohlc(record):
    """True when the candle satisfies every OHLC invariant."""
    return not ohlc_codes(record)


def validate_spread(record):
    """Spread evidence: explicit value must agree with the documented bid/ask."""
    codes = []
    if record.bid is not None and record.ask is not None:
        if record.ask < record.bid:
            codes.append("CROSSED_QUOTE")
        if record.spread is not None and record.spread != record.ask - record.bid:
            codes.append("SPREAD_DOES_NOT_MATCH_BID_ASK")
    elif record.spread is not None and record.spread_unit == "unavailable":
        codes.append("SPREAD_WITHOUT_DOCUMENTED_UNIT")
    if record.spread is not None and record.spread < 0:
        codes.append("NEGATIVE_SPREAD")
    return tuple(codes)


def validate_volume(record):
    """Volume is either absent or a nonnegative quantity of its declared type."""
    codes = []
    if record.real_volume is not None and record.real_volume < 0:
        codes.append("NEGATIVE_REAL_VOLUME")
    if record.tick_volume is not None and record.tick_volume < 0:
        codes.append("NEGATIVE_TICK_VOLUME")
    # A source may legitimately supply both a traded base-asset quantity and a
    # trade count (Binance klines do).  The dataset manifest documents which is
    # which, so both being present is not itself an error.
    return tuple(codes)


def validate_candle(record, policy):
    """Structural checks for a single candle, independent of its neighbours."""
    codes = list(ohlc_codes(record)) + list(validate_spread(record)) + list(validate_volume(record))
    if record.timestamp_utc > policy.as_of_utc:
        codes.append("FUTURE_TIMESTAMP")
    interval = timedelta(minutes=policy.expected_interval_minutes)
    if record.timestamp_utc.minute % policy.expected_interval_minutes:
        codes.append("MISALIGNED_TIMESTAMP")
    if record.timestamp_utc.second or record.timestamp_utc.microsecond:
        codes.append("MISALIGNED_TIMESTAMP")
    return tuple(dict.fromkeys(codes))


def detect_duplicates(records):
    """Split duplicate timestamps into exact repeats and conflicting candles.

    A timestamp is only "exact" when every row carrying it agrees on every
    execution-relevant field: OHLC, base volume, trade count, quote volume and
    taker volumes.  Rows that differ only in volume or trade count are
    conflicts, not exact duplicates.

    A/B/A is a conflict, not an exact duplicate.  The group is examined as a
    whole: if any row at a timestamp differs from the first, the whole group is
    conflicting.  Treating the third row as an exact duplicate of the first
    would silently drop a genuinely conflicting series.
    """
    grouped = {}
    order = []
    for record in records:
        if record.timestamp_utc not in grouped:
            grouped[record.timestamp_utc] = []
            order.append(record.timestamp_utc)
        grouped[record.timestamp_utc].append(record)
    exact = []
    conflicts = {}
    for timestamp in order:
        rows = grouped[timestamp]
        if len(rows) < 2:
            continue
        first = rows[0]
        if all(_same_execution_fields(first, row) for row in rows[1:]):
            exact.extend(rows[1:])
        else:
            conflicts[timestamp] = rows
    return exact, conflicts


def _same_execution_fields(left, right):
    """Compare every field that would change an execution decision."""
    return (
        (left.open, left.high, left.low, left.close)
        == (right.open, right.high, right.low, right.close)
        and left.real_volume == right.real_volume
        and left.tick_volume == right.tick_volume
        and left.quote_volume == right.quote_volume
        and left.taker_buy_base_volume == right.taker_buy_base_volume
        and left.taker_buy_quote_volume == right.taker_buy_quote_volume
    )


def _same_ohlc(left, right):
    return (left.open, left.high, left.low, left.close) == (right.open, right.high, right.low, right.close)


def detect_out_of_order(records, expected_interval_minutes=1):
    """Rows whose timestamp does not advance by exactly one interval, by source order."""
    expected = timedelta(minutes=expected_interval_minutes)
    problems = []
    previous = None
    for record in records:
        if previous is not None and record.timestamp_utc < previous.timestamp_utc + expected:
            problems.append(record)
        previous = record
    return tuple(problems)


def detect_outliers(records, policy):
    """Classify unusual candles without deleting them.

    A move is compared with the median absolute move of its neighbours, so a
    single genuine trend day is not flagged merely for being large.
    """
    ordered = sorted(records, key=lambda record: record.timestamp_utc)
    if len(ordered) < 3:
        return ()
    baseline = _median_true_range(ordered)
    observations = []
    for index, record in enumerate(ordered):
        previous_close = ordered[index - 1].close if index else record.open
        if previous_close <= 0:
            continue
        jump = abs(record.close - previous_close) / previous_close
        true_range = max(record.high, previous_close) - min(record.low, previous_close)
        limit = baseline * policy.outlier_atr_multiple
        if jump >= policy.extreme_jump_ratio and limit > 0 and true_range > limit:
            observations.append(OutlierObservation(
                timestamp_utc=record.timestamp_utc,
                classification=OutlierClass.SUSPECTED_BAD_DATA,
                detail=(f"close moved {jump:.6f} from the previous close while the true range "
                        f"{true_range} exceeded {policy.outlier_atr_multiple} times the median "
                        f"true range {baseline}"),
            ))
        elif jump >= policy.extreme_jump_ratio:
            observations.append(OutlierObservation(
                timestamp_utc=record.timestamp_utc,
                classification=OutlierClass.VALID_EXTREME_MOVE,
                detail=f"close moved {jump:.6f} from the previous close within normal range expansion",
            ))
    return tuple(observations)


def _median_true_range(ordered):
    ranges = []
    for index, record in enumerate(ordered):
        previous_close = ordered[index - 1].close if index else record.open
        value = max(record.high, previous_close) - min(record.low, previous_close)
        if value > 0:
            ranges.append(value)
    if not ranges:
        return Decimal("0")
    ranges.sort()
    middle = len(ranges) // 2
    if len(ranges) % 2:
        return ranges[middle]
    return (ranges[middle - 1] + ranges[middle]) / 2


def validate_dataset(records, policy):
    """Full single-dataset pass; returns the validated set plus quarantine evidence."""
    records = tuple(records)
    codes = {}

    def note(code, count=1):
        codes[code] = codes.get(code, 0) + count

    exact_duplicates, conflicts = detect_duplicates(records)
    # CandleRecord compares by value, so membership must be by identity: the
    # first row of an exact-duplicate run is the survivor and must not be
    # dropped along with the repeats that share its values.
    exact_duplicate_ids = {id(record) for record in exact_duplicates}
    for record in exact_duplicates:
        note("DUPLICATE_EXACT_ROW")
    conflicting_timestamps = set(conflicts)
    conflicting_rows = sum(len(rows) for rows in conflicts.values())
    for _ in conflicting_timestamps:
        note("DUPLICATE_CONFLICTING_CANDLE")
    for record in exact_duplicates:
        note(f"duplicate_at:{record.timestamp_utc.isoformat()}")

    candidates = []
    quarantined = []
    seen_timestamps = set()
    for record in records:
        if record.timestamp_utc in conflicting_timestamps:
            seen_timestamps.add(record.timestamp_utc)
            quarantined.append(QuarantineRecord(
                record=record,
                reason="DUPLICATE_CONFLICTING_CANDLE",
                detail=("multiple rows share this timestamp with different OHLC values; "
                        "no row is preferred and all are quarantined"),
            ))
            continue
        if id(record) in exact_duplicate_ids:
            continue
        if record.timestamp_utc in seen_timestamps:
            continue
        seen_timestamps.add(record.timestamp_utc)
        issues = validate_candle(record, policy)
        if issues:
            for code in issues:
                note(code)
            quarantined.append(QuarantineRecord(
                record=record,
                reason=issues[0],
                detail="; ".join(issues),
            ))
            continue
        candidates.append(record)

    out_of_order = set()
    previous = None
    step = timedelta(minutes=policy.expected_interval_minutes)
    for record in records:
        if previous is not None and record.timestamp_utc < previous.timestamp_utc + step:
            out_of_order.add(record.timestamp_utc)
            note("OUT_OF_ORDER_ROW")
        previous = record

    # Chronology is repaired only by re-sorting the *accepted* set; the source
    # order problem itself is reported above and never hidden.
    valid = sorted(candidates, key=lambda record: record.timestamp_utc)
    outliers = detect_outliers(valid, policy)
    for observation in outliers:
        note(f"outlier:{observation.classification.value}")

    invalid_ohlc_rows = sum(1 for item in quarantined if ohlc_codes(item.record))
    invalid_timestamp_rows = sum(
        1 for item in quarantined if "MISALIGNED_TIMESTAMP" in item.detail or "INVALID_TIMESTAMP" in item.detail)
    future_rows = sum(1 for item in quarantined if "FUTURE_TIMESTAMP" in item.detail)

    cleaned_codes = {}
    for code, count in codes.items():
        if code.startswith("duplicate_at:"):
            continue
        cleaned_codes[code] = count

    return ValidationOutcome(
        valid=tuple(valid),
        quarantined=tuple(quarantined),
        outliers=outliers,
        total_rows=len(records),
        duplicate_rows=len(exact_duplicates),
        conflicting_duplicate_rows=conflicting_rows,
        out_of_order_rows=len(out_of_order),
        invalid_ohlc_rows=invalid_ohlc_rows,
        invalid_timestamp_rows=invalid_timestamp_rows,
        future_rows=future_rows,
        codes=tuple(sorted(cleaned_codes.items())),
    )
