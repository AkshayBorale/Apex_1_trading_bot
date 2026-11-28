"""M1 to M5 aggregation.

An M5 candle is only complete when all five M1 intervals exist.  Incomplete
windows are never silently promoted: they are either excluded or marked
incomplete, and every aggregated candle keeps lineage to the M1 rows it came
from.  Aggregated candles drop quote-level fields (bid/ask/spread) because a
single spread cannot represent five minutes of quotes.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional, Tuple

from .enums import AggregationPolicy, CandleQuality, PriceBasis, Timeframe
from .exceptions import ConfigurationError
from .models import CandleRecord, SupportCandle

M5_MINUTES = 5


@dataclass(frozen=True)
class AggregationResult:
    """Aggregated candles plus the completeness accounting for the run."""

    support: Tuple[SupportCandle, ...]
    policy: AggregationPolicy
    complete: int
    incomplete: int
    excluded: int
    first_utc: Optional[datetime]
    last_utc: Optional[datetime]

    def __post_init__(self):
        object.__setattr__(self, "support", tuple(self.support))

    @property
    def total(self):
        return self.complete + self.incomplete + self.excluded

    def to_dict(self):
        return {
            "policy": self.policy.value,
            "total_windows": self.total,
            "complete_windows": self.complete,
            "incomplete_windows": self.incomplete,
            "excluded_windows": self.excluded,
            "first_utc": None if self.first_utc is None else _iso(self.first_utc),
            "last_utc": None if self.last_utc is None else _iso(self.last_utc),
        }


def aggregate_m1_to_m5(candles, policy=AggregationPolicy.MARK_INCOMPLETE):
    """Aggregate validated M1 candles into M5 windows."""
    if not isinstance(policy, AggregationPolicy):
        raise ConfigurationError("policy must be an AggregationPolicy")

    ordered = sorted(candles, key=lambda candle: candle.timestamp_utc)
    for candle in ordered:
        if candle.timeframe is not Timeframe.M1:
            raise ConfigurationError("aggregation accepts M1 candles only")

    buckets = {}
    for candle in ordered:
        buckets.setdefault(_bucket_start(candle.timestamp_utc), []).append(candle)

    support = []
    complete = 0
    incomplete = 0
    excluded = 0
    for start in sorted(buckets):
        members = buckets[start]
        offsets = {int((member.timestamp_utc - start).total_seconds() // 60) for member in members}
        present = len(offsets)
        is_complete = present == M5_MINUTES and offsets == set(range(M5_MINUTES))
        if not is_complete and policy is AggregationPolicy.EXCLUDE_INCOMPLETE:
            excluded += 1
            continue
        candle = _build_candle(start, members, is_complete)
        basis = (
            "five consecutive M1 intervals present"
            if is_complete
            else "M1 intervals absent: " + ",".join(str(offset) for offset in sorted(set(range(M5_MINUTES)) - offsets))
        )
        support.append(SupportCandle(
            candle=candle,
            complete=is_complete,
            present_minutes=present,
            lineage_timestamps=tuple(member.timestamp_utc for member in members),
            lineage_source_rows=tuple(member.source_row for member in members),
            status_basis=basis,
        ))
        if is_complete:
            complete += 1
        else:
            incomplete += 1

    return AggregationResult(
        support=tuple(support),
        policy=policy,
        complete=complete,
        incomplete=incomplete,
        excluded=excluded,
        first_utc=None if not support else support[0].candle.timestamp_utc,
        last_utc=None if not support else support[-1].candle.timestamp_utc,
    )


def _bucket_start(moment):
    floored = moment.replace(minute=(moment.minute // M5_MINUTES) * M5_MINUTES, second=0, microsecond=0)
    return floored.astimezone(timezone.utc)


def _build_candle(start, members, complete):
    first = members[0]
    last = members[-1]
    tick_volume = _sum_optional(member.tick_volume for member in members)
    real_volume = _sum_optional(member.real_volume for member in members)
    return CandleRecord(
        symbol=first.symbol,
        source_symbol=first.source_symbol,
        provider=first.provider,
        market_type=first.market_type,
        timeframe=Timeframe.M5,
        timestamp_utc=start,
        open=first.open,
        high=max(member.high for member in members),
        low=min(member.low for member in members),
        close=last.close,
        source_file=first.source_file,
        source_row=first.source_row,
        quality_status=CandleQuality.VALID if complete else CandleQuality.INCOMPLETE,
        tick_volume=tick_volume,
        real_volume=real_volume,
        bid=None,
        ask=None,
        spread=None,
        price_basis=first.price_basis,
        spread_unit="unavailable",
    )


def _sum_optional(values):
    """Sum only when every member supplies the value; a partial sum is not a total."""
    collected = list(values)
    if not collected or any(value is None for value in collected):
        return None
    total = collected[0]
    for value in collected[1:]:
        total = total + value
    return total


def _iso(moment):
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
