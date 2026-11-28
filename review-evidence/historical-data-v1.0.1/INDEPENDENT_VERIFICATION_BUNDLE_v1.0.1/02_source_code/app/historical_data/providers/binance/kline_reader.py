"""Reader for the verified Binance Spot monthly 1m kline layout.

The monthly CSV carries **no header row** and twelve columns::

    open_time, open, high, low, close, volume, close_time, quote_volume,
    trades, taker_buy_base_volume, taker_buy_quote_volume, ignore

``open_time`` and ``close_time`` are epoch values whose unit changed from
milliseconds to microseconds on 2025-01-01, so the unit is inferred per value
from its digit count rather than assumed from the archive date.

The reader is strict about what it can prove structurally: a non-numeric price,
a non-finite value, a non-positive price, a negative volume, an off-minute open
time or a wrong column count is rejected with its physical source line number.
Cross-field ordering (``high < low`` and friends) is *not* rejected here: the
core validator quarantines those candles so they stay visible in the report
instead of vanishing from the dataset.
"""
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from ...csv_reader import ParsedRow, parse_binance_open_time, read_binance_rows
from ...exceptions import RowParseError
from .exceptions import KlineSchemaError

KLINE_COLUMNS = (
    "open_time", "open", "high", "low", "close", "volume", "close_time",
    "quote_volume", "trades", "taker_buy_base_volume", "taker_buy_quote_volume",
    "ignore",
)
KLINE_WIDTH = len(KLINE_COLUMNS)
OPEN_TIME_INDEX = 0
CLOSE_TIME_INDEX = 6


@dataclass(frozen=True)
class KlineRow:
    """One source kline row, parsed but not yet validated or normalized."""

    row_number: int
    open_time_utc: datetime
    close_time_utc: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    base_volume: Decimal
    quote_volume: Decimal
    trades: int
    taker_buy_base_volume: Decimal
    taker_buy_quote_volume: Decimal

    def __post_init__(self):
        for name in ("open_time_utc", "close_time_utc"):
            value = getattr(self, name)
            if value.tzinfo is None or value.utcoffset() is None:
                raise KlineSchemaError(f"{name} must be timezone-aware")


@dataclass(frozen=True)
class KlineScan:
    """Every row of one CSV, split into parsed rows and *reported* rejects."""

    rows: tuple
    rejected: tuple
    data_rows: int
    header_present: bool

    @property
    def rejected_count(self):
        return len(self.rejected)

    def to_dict(self):
        return {
            "data_rows": self.data_rows,
            "parsed_rows": len(self.rows),
            "rejected_rows": self.rejected_count,
            "header_present": self.header_present,
            "rejected": [
                {"source_row": row_number, "reason": reason}
                for row_number, reason in self.rejected
            ],
        }


def _decimal(text, field_name, row_number, *, positive):
    try:
        value = Decimal(text)
    except (InvalidOperation, ValueError):
        raise KlineSchemaError(f"row {row_number}: {field_name} is not a decimal: {text!r}") from None
    if not value.is_finite():
        raise KlineSchemaError(f"row {row_number}: {field_name} is not finite: {text!r}")
    if positive and value <= 0:
        raise KlineSchemaError(f"row {row_number}: {field_name} must be positive, got {text!r}")
    if not positive and value < 0:
        raise KlineSchemaError(f"row {row_number}: {field_name} must be nonnegative, got {text!r}")
    return value


def _trades(text, row_number):
    stripped = text.strip()
    try:
        value = Decimal(stripped)
    except (InvalidOperation, ValueError):
        raise KlineSchemaError(f"row {row_number}: trades is not a number: {text!r}") from None
    if not value.is_finite() or value < 0:
        raise KlineSchemaError(f"row {row_number}: trades must be a nonnegative count, got {text!r}")
    if value != value.to_integral_value():
        raise KlineSchemaError(f"row {row_number}: trades must be a whole count, got {text!r}")
    return int(value)


def _epoch_to_utc(text, field_name, row_number):
    """Convert a Binance epoch value to UTC, inferring the unit from its width.

    Binance switched the kline epoch unit from milliseconds to microseconds on
    2025-01-01, so a 24-month window spans both and the width is the only safe
    signal.  The fractional part is preserved, not truncated.
    """
    stripped = text.strip()
    if not stripped.isdigit():
        raise KlineSchemaError(f"row {row_number}: {field_name} is not an epoch value: {text!r}")
    digits = len(stripped)
    if digits == 16:
        divisor, micro_factor = 1_000_000, 1
    elif digits == 13:
        divisor, micro_factor = 1_000, 1_000
    else:
        raise KlineSchemaError(
            f"row {row_number}: {field_name} has {digits} digits, expected 13 "
            f"(milliseconds) or 16 (microseconds)")
    seconds, remainder = divmod(int(stripped), divisor)
    return datetime.fromtimestamp(seconds, tz=timezone.utc).replace(
        microsecond=remainder * micro_factor)


def parse_kline_row(parsed_row):
    """Parse one :class:`ParsedRow` into a :class:`KlineRow`."""
    if not isinstance(parsed_row, ParsedRow):
        raise KlineSchemaError("parse_kline_row expects a ParsedRow")
    number = parsed_row.row_number
    if parsed_row.width != KLINE_WIDTH:
        raise KlineSchemaError(
            f"row {number}: expected {KLINE_WIDTH} columns, found {parsed_row.width}")
    values = parsed_row.values

    # The open time must land on a whole minute: a shifted minute would break
    # the M1 grid and silently duplicate or drop an interval.  The core parser's
    # error is re-raised as this provider's schema error so callers only need to
    # handle one failure type at the archive boundary.
    try:
        open_time = parse_binance_open_time(values[OPEN_TIME_INDEX], row_number=number)
    except RowParseError as error:
        raise KlineSchemaError(str(error)) from None
    close_time = _epoch_to_utc(values[CLOSE_TIME_INDEX], "close_time", number)
    span = (close_time - open_time).total_seconds()
    if not 0 < span <= 60:
        raise KlineSchemaError(
            f"row {number}: close_time is {span:.3f}s after open_time, expected within one minute")

    return KlineRow(
        row_number=number,
        open_time_utc=open_time,
        close_time_utc=close_time,
        open=_decimal(values[1], "open", number, positive=True),
        high=_decimal(values[2], "high", number, positive=True),
        low=_decimal(values[3], "low", number, positive=True),
        close=_decimal(values[4], "close", number, positive=True),
        base_volume=_decimal(values[5], "volume", number, positive=False),
        quote_volume=_decimal(values[7], "quote_volume", number, positive=False),
        trades=_trades(values[8], number),
        taker_buy_base_volume=_decimal(values[9], "taker_buy_base_volume", number, positive=False),
        taker_buy_quote_volume=_decimal(values[10], "taker_buy_quote_volume", number, positive=False),
    )


def read_kline_rows(path):
    """Yield :class:`KlineRow` for every data row, raising on the first bad row."""
    for parsed in read_binance_rows(path):
        yield parse_kline_row(parsed)


def scan_kline_csv(path):
    """Read a whole CSV, keeping good rows and *reporting* every rejected row.

    Nothing is silently skipped: a malformed row is recorded with its physical
    line number and the reason it was refused.
    """
    rows = []
    rejected = []
    data_rows = 0
    header_present = False
    with open(path, "r", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        for values in reader:
            if not values or all(not value.strip() for value in values):
                continue
            if reader.line_num == 1 and not values[0].strip().lstrip("-").isdigit():
                header_present = True
                continue
            data_rows += 1
            parsed = ParsedRow(reader.line_num, tuple(value.strip() for value in values))
            try:
                rows.append(parse_kline_row(parsed))
            except KlineSchemaError as error:
                rejected.append((parsed.row_number, str(error)))
    return KlineScan(rows=tuple(rows), rejected=tuple(rejected),
                     data_rows=data_rows, header_present=header_present)
