"""Normalization of verified Binance klines into the canonical APEX candle.

The canonical model is the existing :class:`~app.historical_data.models.CandleRecord`;
no second candle type is introduced.  Every normalized record keeps its full
provenance: the provider, the market type, the original pair, the archive, the
source file and the physical source line.

Prices and volumes stay ``Decimal`` end to end.  The canonical CSV writes them
with ``format(value, "f")`` so the exact source precision is preserved instead
of being re-rendered through a float.
"""
import csv
import io
from datetime import timezone
from pathlib import Path

from ...enums import CandleQuality, MarketType, PriceBasis, Timeframe
from ...models import CandleRecord
from .archive_resolver import ArchiveTarget
from .kline_reader import KlineRow

PROVIDER_ID = "binance"
PROVIDER_NAME = "Binance"
VOLUME_TYPE_NOTE = "base-asset traded volume from exchange klines"

CANONICAL_HEADER = (
    "symbol", "source_symbol", "provider", "market_type", "timeframe",
    "timestamp_utc", "open", "high", "low", "close", "base_volume",
    "quote_volume", "trades", "taker_buy_base_volume", "taker_buy_quote_volume",
    "price_basis", "source_file", "source_row",
)


def normalize_row(row, target, source_file):
    """Convert one :class:`KlineRow` into a canonical :class:`CandleRecord`."""
    if not isinstance(row, KlineRow):
        raise TypeError("normalize_row expects a KlineRow")
    if not isinstance(target, ArchiveTarget):
        raise TypeError("normalize_row expects an ArchiveTarget")
    return CandleRecord(
        symbol=target.symbol,
        source_symbol=target.symbol,
        provider=PROVIDER_ID,
        market_type=MarketType.SPOT,
        timeframe=Timeframe.M1,
        timestamp_utc=row.open_time_utc,
        open=row.open,
        high=row.high,
        low=row.low,
        close=row.close,
        source_file=source_file,
        source_row=row.row_number,
        quality_status=CandleQuality.VALID,
        tick_volume=row.trades,
        real_volume=row.base_volume,
        quote_volume=row.quote_volume,
        taker_buy_base_volume=row.taker_buy_base_volume,
        taker_buy_quote_volume=row.taker_buy_quote_volume,
        price_basis=PriceBasis.TRADES,
        spread_unit="unavailable",
    )


def normalize_rows(rows, target, source_file):
    """Normalize an ordered sequence of klines into canonical candles."""
    return tuple(normalize_row(row, target, source_file) for row in rows)


def _text(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return format(value, "f")


def canonical_csv_bytes(records):
    """Render canonical candles as deterministic UTF-8 CSV bytes."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CANONICAL_HEADER)
    for record in records:
        writer.writerow((
            record.symbol,
            record.source_symbol,
            record.provider,
            record.market_type.value,
            record.timeframe.value,
            record.timestamp_utc.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            _text(record.open),
            _text(record.high),
            _text(record.low),
            _text(record.close),
            _text(record.real_volume),
            _text(record.quote_volume),
            "" if record.tick_volume is None else record.tick_volume,
            _text(record.taker_buy_base_volume),
            _text(record.taker_buy_quote_volume),
            record.price_basis.value,
            record.source_file,
            record.source_row,
        ))
    return buffer.getvalue().encode("utf-8")


def write_canonical_csv(records, path):
    """Write canonical CSV atomically and return its SHA-256.

    The normalized store is a reproducible work product of the raw archive, so
    rewriting it with identical bytes is safe.  The write is still atomic: a
    half-written canonical file must never be readable as a complete dataset.
    """
    import hashlib
    import os
    import uuid

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = canonical_csv_bytes(records)
    temporary = target.parent / f".{target.name}.{uuid.uuid4().hex}.partial"
    try:
        temporary.write_bytes(payload)
        os.replace(temporary, target)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
    return hashlib.sha256(payload).hexdigest()


def read_canonical_csv(path, provider=PROVIDER_ID, market_type=MarketType.SPOT):
    """Read a canonical CSV back into :class:`CandleRecord` objects.

    This is the downstream-compatibility check: the normalized file must be
    consumable through the same canonical model the rest of the project uses.
    """
    from decimal import Decimal

    from ...exceptions import SchemaError

    records = []
    with open(path, "r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [name for name in CANONICAL_HEADER if name not in (reader.fieldnames or ())]
        if missing:
            raise SchemaError(f"canonical CSV is missing columns: {', '.join(missing)}")
        for row in reader:
            from datetime import datetime
            stamp = datetime.fromisoformat(row["timestamp_utc"].replace("Z", "+00:00"))
            records.append(CandleRecord(
                symbol=row["symbol"],
                source_symbol=row["source_symbol"],
                provider=row["provider"],
                market_type=MarketType(row["market_type"]),
                timeframe=Timeframe(row["timeframe"]),
                timestamp_utc=stamp,
                open=Decimal(row["open"]),
                high=Decimal(row["high"]),
                low=Decimal(row["low"]),
                close=Decimal(row["close"]),
                source_file=row["source_file"],
                source_row=int(row["source_row"]),
                tick_volume=int(row["trades"]) if row["trades"] else None,
                real_volume=Decimal(row["base_volume"]) if row["base_volume"] else None,
                quote_volume=Decimal(row["quote_volume"]) if row["quote_volume"] else None,
                taker_buy_base_volume=(
                    Decimal(row["taker_buy_base_volume"]) if row["taker_buy_base_volume"] else None),
                taker_buy_quote_volume=(
                    Decimal(row["taker_buy_quote_volume"]) if row["taker_buy_quote_volume"] else None),
                price_basis=PriceBasis(row["price_basis"]),
            ))
    return tuple(records)
