"""Explicit market calendars.

Missing minutes are only called "expected closures" when a calendar says so.
Each calendar records *how* it was established, because a generic session
template is not the same evidence as a provider's published session table.
Instruments are therefore never assumed to share a trading calendar.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from .exceptions import ConfigurationError

WEEKDAY_NAMES = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")


class MarketCalendar:
    """Base calendar: subclasses answer whether a UTC minute should have data.

    The identity attributes are declared as annotations only (no class-level
    values).  A concrete value on the base class would be inherited by a
    dataclass subclass and mistaken for a field default, which would make the
    required fields that follow it illegal.
    """

    name: str
    verified: bool
    source: str

    def is_expected(self, minute_utc):
        raise NotImplementedError

    def describe(self):
        return {
            "name": self.name,
            "verified": self.verified,
            "source": self.source,
            "type": type(self).__name__,
        }


@dataclass(frozen=True)
class ContinuousCalendar(MarketCalendar):
    """A 24/7 venue: every minute is expected, including weekends."""

    name: str = "CONTINUOUS_24_7"
    verified: bool = True
    source: str = (
        "Venue documents continuous trading with no scheduled daily or weekend "
        "closure (spot crypto exchange schedule)."
    )

    def is_expected(self, minute_utc):
        _require_utc(minute_utc)
        return True


@dataclass(frozen=True)
class WeeklySessionCalendar(MarketCalendar):
    """A weekly session with an optional daily maintenance break.

    ``open_weekday``/``close_weekday`` use ``datetime.weekday()`` numbering
    (Monday=0 .. Sunday=6).  The calendar is only "verified" when its hours were
    confirmed against the provider's own published session table.
    """

    name: str
    open_weekday: int
    open_hour_utc: int
    close_weekday: int
    close_hour_utc: int
    verified: bool
    source: str
    daily_break_start_hour_utc: Optional[int] = None
    daily_break_minutes: int = 0

    def __post_init__(self):
        for attribute in ("open_weekday", "close_weekday"):
            value = getattr(self, attribute)
            if type(value) is not int or not 0 <= value <= 6:
                raise ConfigurationError(f"{attribute} must be an integer weekday 0..6")
        for attribute in ("open_hour_utc", "close_hour_utc"):
            value = getattr(self, attribute)
            if type(value) is not int or not 0 <= value <= 23:
                raise ConfigurationError(f"{attribute} must be an integer hour 0..23")
        if type(self.verified) is not bool:
            raise ConfigurationError("verified must be a bool")
        if type(self.source) is not str or not self.source.strip():
            raise ConfigurationError("source documentation is required")
        if self.daily_break_start_hour_utc is not None:
            if type(self.daily_break_start_hour_utc) is not int or not 0 <= self.daily_break_start_hour_utc <= 23:
                raise ConfigurationError("daily_break_start_hour_utc must be an integer hour 0..23")
            if type(self.daily_break_minutes) is not int or self.daily_break_minutes <= 0:
                raise ConfigurationError("daily_break_minutes must be a positive integer")
        elif self.daily_break_minutes:
            raise ConfigurationError("daily_break_minutes requires daily_break_start_hour_utc")

    def is_expected(self, minute_utc):
        minute = _require_utc(minute_utc)
        weekday = minute.weekday()
        hour = minute.hour
        if weekday == 5:
            return False  # Saturday: the weekly session is closed.
        if weekday == self.open_weekday and hour < self.open_hour_utc:
            return False
        if weekday == self.close_weekday and hour >= self.close_hour_utc:
            return False
        if self.daily_break_start_hour_utc is not None:
            break_end = self.daily_break_start_hour_utc + self.daily_break_minutes // 60
            if self.daily_break_start_hour_utc <= hour < break_end:
                return False
        return True

    def describe(self):
        payload = super().describe()
        payload.update({
            "open": f"{WEEKDAY_NAMES[self.open_weekday]} {self.open_hour_utc:02d}:00 UTC",
            "close": f"{WEEKDAY_NAMES[self.close_weekday]} {self.close_hour_utc:02d}:00 UTC",
            "daily_break": (
                None if self.daily_break_start_hour_utc is None
                else f"{self.daily_break_start_hour_utc:02d}:00 UTC for {self.daily_break_minutes} minutes"
            ),
        })
        return payload


CRYPTO_CALENDAR = ContinuousCalendar()

# HistData publishes gold CFDs on a Sunday-evening-to-Friday-evening week in EST.
# 22:00 UTC open / 22:00 UTC close is the EST session expressed in UTC for the
# northern-hemisphere winter; the template is *not* confirmed against the
# provider's published session table, so the calendar is marked unverified and
# gap classification degrades to WEEKEND_CLOSURE/UNKNOWN_CALENDAR rather than
# claiming an expected closure.
GOLD_CFD_CALENDAR = WeeklySessionCalendar(
    name="GOLD_CFD_WEEKLY_EST_TEMPLATE",
    open_weekday=6,
    open_hour_utc=22,
    close_weekday=4,
    close_hour_utc=22,
    verified=False,
    source=(
        "Generic spot-gold CFD session template (Sunday 22:00 UTC open, Friday "
        "22:00 UTC close, 22:00-23:00 UTC daily break). Not confirmed against the "
        "provider's published session table, so closures are reported as unverified."
    ),
    daily_break_start_hour_utc=22,
    daily_break_minutes=60,
)

_CALENDARS = {
    "XAUUSD": GOLD_CFD_CALENDAR,
    "BTCUSD": CRYPTO_CALENDAR,
    "ETHUSD": CRYPTO_CALENDAR,
    # Binance Spot pairs keep their USDT quote in the canonical symbol.  Spot
    # crypto trades continuously, but an unplanned exchange maintenance halt is
    # *not* a documented closure, so it is reported as missing data rather than
    # excused by the calendar.
    "BTCUSDT": CRYPTO_CALENDAR,
    "ETHUSDT": CRYPTO_CALENDAR,
}


def calendar_for(symbol):
    """Return the declared calendar for a canonical symbol.

    An unknown symbol raises instead of silently inheriting another market's
    schedule.
    """
    key = str(symbol).strip().upper()
    if key not in _CALENDARS:
        raise ConfigurationError(f"no market calendar declared for symbol {symbol!r}")
    return _CALENDARS[key]


def _require_utc(value):
    if not isinstance(value, datetime):
        raise ConfigurationError("a timezone-aware datetime is required")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ConfigurationError("naive timestamps are not accepted by a market calendar")
    return value.astimezone(timezone.utc)


def iter_expected_minutes(calendar, start_utc, end_utc):
    """Yield every expected UTC minute in ``[start_utc, end_utc)``."""
    start = _require_utc(start_utc)
    end = _require_utc(end_utc)
    if end < start:
        raise ConfigurationError("end must not precede start")
    minute = start
    step = timedelta(minutes=1)
    while minute < end:
        if calendar.is_expected(minute):
            yield minute
        minute += step
