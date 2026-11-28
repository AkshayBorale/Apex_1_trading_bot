"""Deterministic resolution of Binance Spot monthly kline archives.

Only facts verified against the provider's own repository are encoded here:

* the host is ``data.binance.vision``;
* monthly spot klines live under
  ``/data/spot/monthly/klines/{SYMBOL}/{INTERVAL}/``;
* the archive is ``{SYMBOL}-{INTERVAL}-{YYYY}-{MM}.zip`` with a sibling
  ``.CHECKSUM`` file in ``sha256sum`` format;
* the CSV inside is named like the archive with a ``.csv`` suffix;
* the interval directory name is ``1m`` for one-minute klines.

Nothing is guessed: an unknown symbol, interval, or a month that has not closed
in UTC is rejected instead of being resolved to a plausible-looking URL.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from .exceptions import ArchiveRangeError, UnsupportedIntervalError, UnsupportedSymbolError

ARCHIVE_HOST = "data.binance.vision"
ARCHIVE_URL_TEMPLATE = (
    "https://data.binance.vision/data/spot/monthly/klines/"
    "{symbol}/{interval}/{symbol}-{interval}-{year:04d}-{month:02d}.zip"
)

#: symbol -> (base asset, quote asset).  The quote is USDT and stays USDT.
SUPPORTED_SYMBOLS = {
    "BTCUSDT": ("BTC", "USDT"),
    "ETHUSDT": ("ETH", "USDT"),
}

#: Only the one-minute interval has a verified layout in this stage.
SUPPORTED_INTERVALS = ("1m",)

#: Monthly archives are published during the following month; a month is only
#: requestable once it has ended in UTC.
MINUTES_IN_MONTH = 28 * 24 * 60


@dataclass(frozen=True)
class ArchiveTarget:
    """One monthly archive, fully resolved and still unverified."""

    symbol: str
    interval: str
    year: int
    month: int
    base_asset: str
    quote_asset: str

    def __post_init__(self):
        if self.symbol not in SUPPORTED_SYMBOLS:
            raise UnsupportedSymbolError(f"unsupported Binance Spot symbol: {self.symbol!r}")
        if self.interval not in SUPPORTED_INTERVALS:
            raise UnsupportedIntervalError(f"unsupported Binance interval: {self.interval!r}")
        if type(self.year) is not int or not 2000 <= self.year <= 2100:
            raise ArchiveRangeError(f"implausible archive year: {self.year!r}")
        if type(self.month) is not int or not 1 <= self.month <= 12:
            raise ArchiveRangeError(f"month must be an integer 1..12, got {self.month!r}")

    @property
    def month_key(self):
        return f"{self.year:04d}-{self.month:02d}"

    @property
    def archive_filename(self):
        return f"{self.symbol}-{self.interval}-{self.month_key}.zip"

    @property
    def checksum_filename(self):
        return f"{self.archive_filename}.CHECKSUM"

    @property
    def csv_filename(self):
        return f"{self.symbol}-{self.interval}-{self.month_key}.csv"

    @property
    def url(self):
        return ARCHIVE_URL_TEMPLATE.format(
            symbol=self.symbol, interval=self.interval, year=self.year, month=self.month)

    @property
    def checksum_url(self):
        return f"{self.url}.CHECKSUM"

    @property
    def month_start_utc(self):
        return datetime(self.year, self.month, 1, tzinfo=timezone.utc)

    @property
    def month_end_utc(self):
        """First minute of the following month; exclusive."""
        if self.month == 12:
            return datetime(self.year + 1, 1, 1, tzinfo=timezone.utc)
        return datetime(self.year, self.month + 1, 1, tzinfo=timezone.utc)

    @property
    def expected_minutes(self):
        return int((self.month_end_utc - self.month_start_utc).total_seconds() // 60)

    @property
    def last_minute_utc(self):
        return self.month_end_utc - timedelta(minutes=1)

    def to_dict(self):
        return {
            "symbol": self.symbol,
            "interval": self.interval,
            "year": self.year,
            "month": self.month,
            "base_asset": self.base_asset,
            "quote_asset": self.quote_asset,
            "url": self.url,
            "checksum_url": self.checksum_url,
            "archive_filename": self.archive_filename,
            "csv_filename": self.csv_filename,
            "month_start_utc": self.month_start_utc.isoformat().replace("+00:00", "Z"),
            "month_end_utc": self.month_end_utc.isoformat().replace("+00:00", "Z"),
            "expected_minutes": self.expected_minutes,
        }


def parse_month(value):
    """Parse ``YYYY-MM`` into ``(year, month)``; anything else is rejected."""
    text = str(value).strip()
    parts = text.split("-")
    if len(parts) != 2 or len(parts[0]) != 4 or len(parts[1]) != 2:
        raise ArchiveRangeError(f"month must have the form YYYY-MM, got {value!r}")
    if not parts[0].isdigit() or not parts[1].isdigit():
        raise ArchiveRangeError(f"month must have the form YYYY-MM, got {value!r}")
    year, month = int(parts[0]), int(parts[1])
    if not 1 <= month <= 12:
        raise ArchiveRangeError(f"month component out of range in {value!r}")
    return year, month


def resolve(symbol, interval, year, month):
    """Return the resolved :class:`ArchiveTarget` for one month."""
    symbol = str(symbol).strip().upper()
    if symbol not in SUPPORTED_SYMBOLS:
        raise UnsupportedSymbolError(
            f"unsupported Binance Spot symbol: {symbol!r}; this stage supports "
            f"{', '.join(sorted(SUPPORTED_SYMBOLS))}")
    if interval not in SUPPORTED_INTERVALS:
        raise UnsupportedIntervalError(
            f"unsupported interval: {interval!r}; this stage supports 1m only")
    base_asset, quote_asset = SUPPORTED_SYMBOLS[symbol]
    return ArchiveTarget(
        symbol=symbol, interval=interval, year=year, month=month,
        base_asset=base_asset, quote_asset=quote_asset)


def latest_complete_month(today=None):
    """The newest UTC calendar month that has fully closed."""
    today = today or datetime.now(timezone.utc).date()
    if isinstance(today, datetime):
        today = today.astimezone(timezone.utc).date()
    if not isinstance(today, date):
        raise ArchiveRangeError("today must be a date or a datetime")
    if today.month == 1:
        return today.year - 1, 12
    return today.year, today.month - 1


def require_complete_month(year, month, today=None):
    """Reject a month that has not ended in UTC."""
    latest_year, latest_month = latest_complete_month(today)
    if (year, month) > (latest_year, latest_month):
        raise ArchiveRangeError(
            f"{year:04d}-{month:02d} has not completed in UTC; the newest complete "
            f"month is {latest_year:04d}-{latest_month:02d}")


def iter_targets(symbol, interval, start, end, today=None):
    """Return every monthly target in ``[start, end]``, inclusive, in order.

    Both bounds are ``YYYY-MM``.  An inverted range is an error: silently
    swapping the bounds would hide a caller mistake.
    """
    start_year, start_month = parse_month(start)
    end_year, end_month = parse_month(end)
    if (start_year, start_month) > (end_year, end_month):
        raise ArchiveRangeError(
            f"start month {start_year:04d}-{start_month:02d} is after end month "
            f"{end_year:04d}-{end_month:02d}")
    targets = []
    year, month = start_year, start_month
    while (year, month) <= (end_year, end_month):
        require_complete_month(year, month, today=today)
        targets.append(resolve(symbol, interval, year, month))
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1
    if len(targets) > 240:
        raise ArchiveRangeError("refusing a range longer than 240 months")
    return tuple(targets)
