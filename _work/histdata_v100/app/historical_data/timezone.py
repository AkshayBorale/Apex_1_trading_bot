"""Explicit source-timezone handling.

A naive timestamp is never assumed to be UTC.  Every conversion requires a
declared :class:`TimezoneSpec` that records how the offset was established, so
a dataset whose source timezone cannot be documented is flagged rather than
silently shifted.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .exceptions import TimezoneError


@dataclass(frozen=True)
class TimezoneSpec:
    """A documented source timezone plus the evidence that established it."""

    name: str
    utc_offset_minutes: int
    observes_dst: bool
    documented_by: str
    evidence: str

    def __post_init__(self):
        if type(self.name) is not str or not self.name:
            raise TimezoneError("timezone name is required")
        if type(self.utc_offset_minutes) is not int or not -720 <= self.utc_offset_minutes <= 840:
            raise TimezoneError("utc_offset_minutes must be an integer within [-720, 840]")
        if type(self.observes_dst) is not bool:
            raise TimezoneError("observes_dst must be bool")
        for field in ("documented_by", "evidence"):
            if type(getattr(self, field)) is not str or not getattr(self, field):
                raise TimezoneError(f"{field} is required: an undocumented timezone cannot be used")

    @property
    def fixed_offset(self):
        return timezone(timedelta(minutes=self.utc_offset_minutes))


UTC = TimezoneSpec(
    name="UTC",
    utc_offset_minutes=0,
    observes_dst=False,
    documented_by="Provider specification",
    evidence="Provider documents UTC (epoch or Z-suffixed) timestamps.",
)

# HistData documents a fixed EST offset with no daylight-saving adjustment.
EST_NO_DST = TimezoneSpec(
    name="EST_NO_DST",
    utc_offset_minutes=-300,
    observes_dst=False,
    documented_by="HistData.com data-file specification",
    evidence=(
        "HistData 'Data Files: Detailed Specification' states: TimeZone: Eastern "
        "Standard Time (EST) time-zone WITHOUT Day Light Savings adjustments."
    ),
)

KNOWN_TIMEZONES = {spec.name: spec for spec in (UTC, EST_NO_DST)}


def get_timezone(name):
    """Look up a registered timezone spec; unknown names fail closed."""
    if type(name) is not str or not name:
        raise TimezoneError("timezone name required")
    try:
        return KNOWN_TIMEZONES[name]
    except KeyError:
        raise TimezoneError(f"unregistered source timezone: {name}") from None


def to_utc(value, spec):
    """Convert a naive source timestamp to UTC using an explicit spec.

    A timezone-aware value is converted as-is only when it agrees with the
    declared offset, which catches a reader that mixed conventions mid-file.
    """
    if not isinstance(value, datetime):
        raise TimezoneError("datetime required")
    if not isinstance(spec, TimezoneSpec):
        raise TimezoneError("TimezoneSpec required; the timezone is never assumed")
    if value.tzinfo is None or value.utcoffset() is None:
        return (value.replace(tzinfo=spec.fixed_offset)).astimezone(timezone.utc)
    offset = int(value.utcoffset().total_seconds() // 60)
    if offset != spec.utc_offset_minutes:
        raise TimezoneError(
            f"timestamp offset {offset} minutes disagrees with declared source timezone {spec.name}"
        )
    return value.astimezone(timezone.utc)


def dst_ambiguity_windows(spec, start_utc, end_utc):
    """Return the US DST transition instants that fall inside a UTC range.

    No conversion is applied here.  The result exists so a report can state
    plainly whether a DST-observing zone was involved; a zone that documents a
    fixed offset (``observes_dst=False``) always returns an empty tuple.
    """
    if not isinstance(spec, TimezoneSpec):
        raise TimezoneError("TimezoneSpec required")
    if not spec.observes_dst:
        return ()
    if not isinstance(start_utc, datetime) or not isinstance(end_utc, datetime):
        raise TimezoneError("utc datetime bounds required")
    if start_utc.tzinfo is None or end_utc.tzinfo is None:
        raise TimezoneError("timezone-aware bounds required")
    if start_utc > end_utc:
        raise TimezoneError("start must not follow end")
    windows = []
    for year in range(start_utc.year, end_utc.year + 1):
        for month, day in _us_dst_transition_days(year):
            instant = datetime(year, month, day, 7, 0, tzinfo=timezone.utc)
            if start_utc <= instant <= end_utc:
                windows.append(instant)
    return tuple(windows)


def _us_dst_transition_days(year):
    """Second Sunday in March and first Sunday in November (US rules)."""
    return ((3, _nth_sunday(year, 3, 2)), (11, _nth_sunday(year, 11, 1)))


def _nth_sunday(year, month, n):
    day = datetime(year, month, 1)
    offset = (6 - day.weekday()) % 7
    return 1 + offset + 7 * (n - 1)
