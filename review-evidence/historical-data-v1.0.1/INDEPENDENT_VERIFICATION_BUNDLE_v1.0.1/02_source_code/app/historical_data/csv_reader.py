"""Structural readers for each supported raw provider layout.

Readers are streaming and side-effect free: they report row numbers with every
value so a quarantine record can always be traced back to its exact source
line.  They never repair, sort, resample or fill data.
"""
import csv
import io
import lzma
import struct
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .enums import SourceFormat
from .exceptions import RowParseError, SchemaError, UnsupportedFormatError
from .models import FileInspection

HISTDATA_FIELDS = ("datetime", "open", "high", "low", "close", "volume")
BINANCE_FIELDS = (
    "open_time", "open", "high", "low", "close", "volume", "close_time",
    "quote_volume", "trades", "taker_buy_base", "taker_buy_quote", "ignore",
)
DUKASCOPY_RECORD_BYTES = 20


@dataclass(frozen=True)
class ParsedRow:
    """One source row, unmodified, with its one-based line number."""

    row_number: int
    values: tuple

    def field(self, index, name):
        try:
            return self.values[index]
        except IndexError:
            raise RowParseError(f"missing field {name}", row_number=self.row_number) from None

    @property
    def width(self):
        return len(self.values)


@dataclass(frozen=True)
class DukascopyTick:
    tick_utc: datetime
    ask: Decimal
    bid: Decimal
    ask_volume: Decimal
    bid_volume: Decimal
    source_row: int


def _open_text(path):
    return Path(path).open("r", encoding="utf-8", newline="")


def inspect_file(path, *, expected_width, has_header, delimiter=";"):
    """Read the file once and report structure without interpreting values."""
    path = Path(path)
    if not path.exists():
        raise SchemaError(f"file does not exist: {path}")
    if not path.is_file():
        raise SchemaError(f"not a regular file: {path}")
    size = path.stat().st_size
    if size == 0:
        raise SchemaError(f"file is empty: {path}")
    widths = {}
    malformed = []
    blank = 0
    data_rows = 0
    columns = ()
    header_seen = False
    with _open_text(path) as handle:
        reader = csv.reader(handle, delimiter=delimiter)
        for line_number, row in enumerate(reader, 1):
            if not row or all(not cell.strip() for cell in row):
                blank += 1
                continue
            if line_number == 1 and has_header:
                columns = tuple(cell.strip() for cell in row)
                header_seen = True
                continue
            data_rows += 1
            widths.setdefault(len(row), 0)
            widths[len(row)] += 1
            if len(row) != expected_width:
                malformed.append(line_number)
    if data_rows == 0:
        raise SchemaError(f"file has no data rows: {path}")
    inconsistent = tuple(line for line in malformed)
    if inconsistent and len(widths) > 1:
        # A width change part-way through the file is a format change, not a bad row.
        dominant = max(widths, key=lambda width: widths[width])
        if dominant != expected_width:
            raise SchemaError(
                f"unexpected field count {dominant} (expected {expected_width}) in {path.name}")
    return FileInspection(
        path=str(path),
        size_bytes=size,
        encoding="utf-8",
        delimiter=delimiter,
        has_header=header_seen,
        columns=columns,
        data_rows=data_rows,
        malformed_rows=inconsistent,
        inconsistent_width_rows=inconsistent if len(widths) > 1 else (),
        blank_rows=blank,
    )


def read_histdata_rows(path):
    """Yield ParsedRow for ``YYYYMMDD HHMMSS;O;H;L;C;V`` lines (no header).

    Row numbers are physical one-based line numbers in the file, so a row
    named in a quarantine record can be opened at that exact line.
    """
    with _open_text(path) as handle:
        reader = csv.reader(handle, delimiter=";")
        for row in reader:
            if not row or all(not cell.strip() for cell in row):
                continue
            yield ParsedRow(reader.line_num, tuple(cell.strip() for cell in row))


def read_binance_rows(path):
    """Yield ParsedRow for the 12-column kline layout, skipping any header.

    Row numbers are physical one-based line numbers in the file.  Spot kline
    archives carry no header, but a leading non-numeric row is skipped so a
    header-prefixed export still parses without shifting every row number.
    """
    with _open_text(path) as handle:
        reader = csv.reader(handle)
        for row in reader:
            if not row or all(not cell.strip() for cell in row):
                continue
            first = row[0].strip()
            if reader.line_num == 1 and not first.lstrip("-").isdigit():
                continue  # documented optional header row
            yield ParsedRow(reader.line_num, tuple(cell.strip() for cell in row))


def parse_histdata_timestamp(text, row_number=None):
    """Parse ``YYYYMMDD HHMMSS`` into a naive datetime (source offset is external)."""
    text = (text or "").strip()
    if len(text) != 15 or text[8] != " ":
        raise RowParseError(f"malformed HistData timestamp {text!r}", row_number=row_number)
    try:
        return datetime.strptime(text, "%Y%m%d %H%M%S")
    except ValueError:
        raise RowParseError(f"invalid HistData timestamp {text!r}", row_number=row_number) from None


def parse_binance_open_time(text, row_number=None):
    """Parse a Binance kline open time into an aware UTC datetime.

    Binance Spot archives changed from epoch milliseconds (13 digits) to epoch
    microseconds (16 digits) on 2025-01-01.  The unit is inferred from the
    digit count so both eras parse correctly; a value that does not land on a
    whole minute is rejected rather than silently truncated.
    """
    text = (text or "").strip()
    if not text.isdigit():
        raise RowParseError(f"malformed Binance open time {text!r}", row_number=row_number)
    digits = len(text)
    if digits == 16:
        divisor, unit = 1_000_000, "microseconds"
    elif digits == 13:
        divisor, unit = 1_000, "milliseconds"
    else:
        raise RowParseError(
            f"unrecognised Binance timestamp width {digits} digits in {text!r}",
            row_number=row_number,
        )
    whole, remainder = divmod(int(text), divisor)
    if remainder:
        raise RowParseError(
            f"kline open time is not a whole second ({unit}) in {text!r}", row_number=row_number)
    if whole % 60:
        raise RowParseError(
            f"kline open time {text!r} is not on a whole minute", row_number=row_number)
    return datetime.fromtimestamp(whole, tz=timezone.utc)


def parse_volume_int(text, row_number=None):
    text = (text or "").strip()
    if not text:
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise RowParseError(f"invalid volume {text!r}", row_number=row_number) from None
    if not value.is_finite() or value < 0:
        raise RowParseError(f"invalid volume {text!r}", row_number=row_number)
    if value != value.to_integral_value():
        raise RowParseError(f"non-integer tick volume {text!r}", row_number=row_number)
    return int(value)


def decode_dukascopy_bi5(payload, hour_start_utc, price_scale=Decimal("0.001")):
    """Decode one hourly .bi5 tick archive into ticks.

    The layout is 20-byte big-endian records: millisecond offset within the
    hour, ask, bid, ask volume, bid volume.  Prices are stored as scaled
    integers; the scale is a documented property of the instrument.
    """
    if hour_start_utc.tzinfo is None:
        raise SchemaError("dukascopy hour start must be timezone-aware UTC")
    if not payload:
        return ()
    try:
        raw = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(payload)
    except lzma.LZMAError as exc:
        raise SchemaError(f"cannot decompress .bi5 payload: {exc}") from None
    if len(raw) % DUKASCOPY_RECORD_BYTES:
        raise SchemaError("decompressed .bi5 payload is not a whole number of records")
    ticks = []
    for index in range(len(raw) // DUKASCOPY_RECORD_BYTES):
        offset, ask_raw, bid_raw, ask_volume, bid_volume = struct.unpack(
            ">3i2f", raw[index * DUKASCOPY_RECORD_BYTES:(index + 1) * DUKASCOPY_RECORD_BYTES])
        if offset < 0 or offset >= 3_600_000:
            raise SchemaError(f"tick {index} offset {offset} is outside the hour")
        tick_time = hour_start_utc + timedelta(milliseconds=offset//1) 
        ticks.append(DukascopyTick(
            tick_utc=tick_time,
            ask=Decimal(ask_raw) * price_scale,
            bid=Decimal(bid_raw) * price_scale,
            ask_volume=Decimal(str(round(ask_volume, 8))),
            bid_volume=Decimal(str(round(bid_volume, 8))),
            source_row=index + 1,
        ))
    return tuple(ticks)


def reader_for(source_format, **kwargs):
    if source_format is SourceFormat.HISTDATA_ASCII_M1:
        return read_histdata_rows
    if source_format is SourceFormat.BINANCE_KLINES_CSV:
        return read_binance_rows
    if source_format is SourceFormat.APEX_CANONICAL_CSV:
        return _read_canonical_rows
    raise UnsupportedFormatError(f"no row reader for {source_format.value}")


def _read_canonical_rows(path):
    """Read the pipeline's own canonical CSV (used for re-import and fixtures)."""
    with _open_text(path) as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise SchemaError("canonical CSV requires a header row")
        for line_number, row in enumerate(reader, 2):
            yield ParsedRow(line_number, tuple(row.get(name, "") for name in reader.fieldnames))


def expected_width(source_format):
    if source_format is SourceFormat.HISTDATA_ASCII_M1:
        return len(HISTDATA_FIELDS)
    if source_format is SourceFormat.BINANCE_KLINES_CSV:
        return len(BINANCE_FIELDS)
    raise UnsupportedFormatError(f"no fixed width for {source_format.value}")


def csv_bytes(rows, header):
    """Build deterministic CSV bytes from already-normalized string rows."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    if header:
        writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")
