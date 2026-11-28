"""Missing-interval detection.

Every expected minute between the first and last observed candle is checked.
Absent minutes are grouped into contiguous runs and classified against the
declared market calendar: an expected minute that is absent is missing data, a
minute the calendar does not expect is a closure.  Nothing is inferred when the
calendar is unknown, and nothing is repaired.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

from .enums import GapClass
from .exceptions import ConfigurationError
from .market_calendar import MarketCalendar
from .models import CandleRecord, GapRecord

# Session labels are analytic buckets over UTC hours, not exchange sessions.
SESSION_BOUNDARIES = (
    (0, "ASIA"),
    (7, "LONDON"),
    (12, "LONDON_NEWYORK_OVERLAP"),
    (16, "NEWYORK"),
    (21, "LATE_NEWYORK"),
)

# A closure is only confirmed when a verified calendar schedules it.  Minutes
# outside an *unverified* calendar's session are scheduled breaks according to
# an unproven rule, so they are counted separately and never presented as
# confirmed closures.
CONFIRMED_CLOSURE_CLASSES = (GapClass.EXPECTED_MARKET_CLOSURE,)
UNVERIFIED_CLOSURE_CLASSES = (GapClass.WEEKEND_CLOSURE,)
CLOSURE_CLASSES = CONFIRMED_CLOSURE_CLASSES + UNVERIFIED_CLOSURE_CLASSES
MISSING_CLASSES = (GapClass.UNEXPLAINED_MISSING_DATA, GapClass.UNKNOWN_CALENDAR)


def session_label(moment):
    """Return the analytic UTC session bucket for a moment."""
    hour = moment.astimezone(timezone.utc).hour
    label = SESSION_BOUNDARIES[0][1]
    for start, name in SESSION_BOUNDARIES:
        if hour >= start:
            label = name
    return label


@dataclass(frozen=True)
class GapReport:
    """Observed coverage and every gap inside it."""

    first_utc: datetime
    last_utc: datetime
    timeframe_minutes: int
    total_minutes_in_range: int
    observed_minutes: int
    expected_minutes: int
    missing_minutes: int
    unexplained_missing_minutes: int
    expected_closure_minutes: int
    duplicate_timestamps: int
    calendar_name: str
    calendar_verified: bool
    gaps: Tuple[GapRecord, ...]
    unverified_closure_minutes: int = 0
    by_date: Tuple[Tuple[str, int], ...] = ()
    by_session: Tuple[Tuple[str, int], ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "gaps", tuple(self.gaps))
        object.__setattr__(self, "by_date", tuple(self.by_date))
        object.__setattr__(self, "by_session", tuple(self.by_session))

    @property
    def missing_intervals(self):
        return len(self.gaps)

    @property
    def longest_gap(self):
        if not self.gaps:
            return None
        best = self.gaps[0]
        for gap in self.gaps[1:]:
            if gap.duration_minutes > best.duration_minutes:
                best = gap
        return best

    @property
    def max_gap_minutes(self):
        longest = self.longest_gap
        return 0 if longest is None else longest.duration_minutes

    def to_dict(self):
        longest = self.longest_gap
        return {
            "first_utc": _iso(self.first_utc),
            "last_utc": _iso(self.last_utc),
            "timeframe_minutes": self.timeframe_minutes,
            "total_minutes_in_range": self.total_minutes_in_range,
            "observed_minutes": self.observed_minutes,
            "expected_minutes": self.expected_minutes,
            "missing_minutes": self.missing_minutes,
            "missing_intervals": self.missing_intervals,
            "unexplained_missing_minutes": self.unexplained_missing_minutes,
            "expected_closure_minutes": self.expected_closure_minutes,
            "unverified_closure_minutes": self.unverified_closure_minutes,
            "duplicate_timestamps": self.duplicate_timestamps,
            "calendar_name": self.calendar_name,
            "calendar_verified": self.calendar_verified,
            "max_gap_minutes": self.max_gap_minutes,
            "longest_gap": None if longest is None else {
                "start_utc": _iso(longest.start_utc),
                "end_utc": _iso(longest.end_utc),
                "missing_minutes": longest.missing_minutes,
                "classification": longest.classification.value,
                "session_label": longest.session_label,
            },
            "by_date": [{"date": day, "missing_minutes": count} for day, count in self.by_date],
            "by_session": [{"session": name, "missing_minutes": count} for name, count in self.by_session],
            "gaps": [
                {
                    "start_utc": _iso(gap.start_utc),
                    "end_utc": _iso(gap.end_utc),
                    "missing_minutes": gap.missing_minutes,
                    "classification": gap.classification.value,
                    "session_label": gap.session_label,
                }
                for gap in self.gaps
            ],
        }


def detect_gaps(candles, calendar=None, timeframe_minutes=1):
    """Return a :class:`GapReport` for the observed range.

    ``candles`` may be unsorted; the report is computed from the sorted unique
    timestamps so the result is deterministic.  Duplicate timestamps are counted
    and reported, never silently merged.
    """
    if type(timeframe_minutes) is not int or timeframe_minutes < 1:
        raise ConfigurationError("timeframe_minutes must be a positive integer")
    if calendar is not None and not isinstance(calendar, MarketCalendar):
        raise ConfigurationError("calendar must be a MarketCalendar or None")

    ordered = sorted(candles, key=lambda candle: candle.timestamp_utc)
    if not ordered:
        raise ConfigurationError("cannot detect gaps in an empty candle sequence")

    stamps = [candle.timestamp_utc for candle in ordered]
    unique = sorted(set(stamps))
    duplicate_timestamps = len(stamps) - len(unique)

    first, last = unique[0], unique[-1]
    step = timedelta(minutes=timeframe_minutes)
    end = last + step
    observed = set(unique)

    missing = []
    expected = 0
    total = 0
    cursor = first
    while cursor < end:
        total += 1
        if calendar is not None and calendar.is_expected(cursor):
            expected += 1
        if cursor not in observed:
            missing.append(cursor)
        cursor += step

    gaps = _group_runs(missing, calendar)
    unexplained = sum(gap.duration_minutes for gap in gaps if gap.classification in MISSING_CLASSES)
    closures = sum(
        gap.duration_minutes for gap in gaps if gap.classification in CONFIRMED_CLOSURE_CLASSES)
    unverified_closures = sum(
        gap.duration_minutes for gap in gaps if gap.classification in UNVERIFIED_CLOSURE_CLASSES)

    by_date = {}
    by_session = {}
    for gap in gaps:
        by_date[gap.start_utc.date().isoformat()] = by_date.get(gap.start_utc.date().isoformat(), 0) + gap.duration_minutes
        by_session[gap.session_label] = by_session.get(gap.session_label, 0) + gap.duration_minutes

    return GapReport(
        first_utc=first,
        last_utc=last,
        timeframe_minutes=timeframe_minutes,
        total_minutes_in_range=total,
        observed_minutes=len(unique),
        expected_minutes=expected if calendar is not None else total,
        missing_minutes=len(missing),
        unexplained_missing_minutes=unexplained,
        expected_closure_minutes=closures,
        duplicate_timestamps=duplicate_timestamps,
        unverified_closure_minutes=unverified_closures,
        calendar_name="UNDECLARED" if calendar is None else calendar.name,
        calendar_verified=False if calendar is None else bool(calendar.verified),
        gaps=tuple(gaps),
        by_date=tuple(sorted(by_date.items())),
        by_session=tuple(sorted(by_session.items())),
    )


def _group_runs(missing, calendar):
    if not missing:
        return ()
    runs = []
    start = missing[0]
    previous = missing[0]
    for moment in missing[1:]:
        if moment - previous == timedelta(minutes=1):
            previous = moment
            continue
        runs.append((start, previous))
        start = moment
        previous = moment
    runs.append((start, previous))

    gaps = []
    for run_start, run_end in runs:
        # A single run can straddle a session boundary: the last expected minute
        # before a close and the following closed minutes are contiguous but are
        # not the same thing.  Split the run wherever the calendar's expectation
        # changes so a weekend closure is never reported as missing data just
        # because one boundary minute should have been present.
        for segment_start, segment_end, expected in _split_by_expectation(
            run_start, run_end, calendar
        ):
            minutes = _run_minutes(segment_start, segment_end)
            gaps.append(GapRecord(
                start_utc=segment_start,
                end_utc=segment_end + timedelta(minutes=1),
                missing_minutes=len(minutes),
                classification=_classify(expected, calendar),
                calendar_name="UNDECLARED" if calendar is None else calendar.name,
                session_label=session_label(segment_start),
            ))
    return gaps


def _split_by_expectation(run_start, run_end, calendar):
    """Split a contiguous run into segments of constant calendar expectation."""
    if calendar is None:
        return ((run_start, run_end, None),)
    segments = []
    segment_start = run_start
    previous = run_start
    previous_expected = calendar.is_expected(run_start)
    for moment in _run_minutes(run_start, run_end)[1:]:
        expected = calendar.is_expected(moment)
        if expected != previous_expected:
            segments.append((segment_start, previous, previous_expected))
            segment_start = moment
            previous_expected = expected
        previous = moment
    segments.append((segment_start, previous, previous_expected))
    return tuple(segments)


def _run_minutes(start, end):
    minutes = []
    cursor = start
    while cursor <= end:
        minutes.append(cursor)
        cursor += timedelta(minutes=1)
    return minutes


def _classify(expected, calendar):
    """Classify a segment whose calendar expectation is constant.

    ``expected`` is True when the minutes should have been present, False when
    the calendar schedules a closure, and None when no calendar was declared.
    """
    if calendar is None or expected is None:
        return GapClass.UNKNOWN_CALENDAR
    if expected:
        return GapClass.UNEXPLAINED_MISSING_DATA
    if calendar.verified:
        return GapClass.EXPECTED_MARKET_CLOSURE
    return GapClass.WEEKEND_CLOSURE


def _iso(moment):
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
