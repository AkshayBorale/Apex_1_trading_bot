"""VWAP with an explicit, per-instrument window/reset policy (STRAT-11).

Policies
--------
``UTC_CALENDAR_DAY``
    Reset at 00:00 UTC.  This is an explicit UTC calendar day, *not* a venue
    trading session: no broker timezone or session opening time is invented
    offline.  (The v1.0.0 label ``SESSION_DAILY`` implied a session definition
    that does not exist in the project.)
``ROLLING_24H``
    A true elapsed 24-hour window anchored on the last candle's end time, so
    bar duration and missing candles are handled correctly.
``ROLLING_BARS``
    A fixed completed-bar count.  Retained only as an explicit, documented
    fallback where a bar-count window is genuinely intended.

The Market Data Engine's ``MarketCandle.volume`` does not carry an exchange
versus tick-volume tag. The Strategy Engine therefore labels every VWAP it
computes with the profile-declared volume basis, and never claims exchange
traded volume when only tick volume exists. If volumes are absent the VWAP is
unavailable and the limitation is recorded on the result.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional, Sequence, Tuple

from ...market_data.models import MarketCandle
from ..config import VOLUME_BASIS_TICK, VOLUME_BASIS_UNAVAILABLE
from ..numeric import ZERO, dec, safe_div


@dataclass(frozen=True)
class VWAPResult:
    value: Optional[Decimal]
    basis: str
    policy: str
    candles_used: int
    note: str = ""

    @property
    def available(self) -> bool:
        return self.value is not None


def _typical_price(candle: MarketCandle) -> Decimal:
    return (candle.high + candle.low + candle.close) / Decimal(3)


def select_session_candles(candles: Sequence[MarketCandle], policy: str,
                           rolling_bars: int = 240) -> Tuple[MarketCandle, ...]:
    """Select the reset window. Pure; depends only on candle timestamps."""
    if not candles:
        return ()
    if policy == "UTC_CALENDAR_DAY":
        anchor_date = candles[-1].start_time.date()
        return tuple(candle for candle in candles if candle.start_time.date() == anchor_date)
    if policy == "ROLLING_24H":
        anchor = candles[-1].end_time - timedelta(hours=24)
        return tuple(candle for candle in candles if candle.end_time > anchor)
    if policy == "ROLLING_BARS":
        if type(rolling_bars) is not int or rolling_bars <= 0:
            raise ValueError("rolling_bars must be a positive integer")
        return tuple(candles[-rolling_bars:])
    raise ValueError(f"unsupported vwap policy {policy!r}")


def compute_vwap(candles: Sequence[MarketCandle], policy: str,
                 rolling_bars: int = 240,
                 volume_basis: str = VOLUME_BASIS_TICK) -> VWAPResult:
    """Volume-weighted average price over the selected window.

    Returns ``value=None`` when there is no window, no usable volume, or the
    window's volume sums to zero. Never silently substitutes a simple mean.
    """
    if volume_basis not in (VOLUME_BASIS_TICK, "TRADED_VOLUME"):
        raise ValueError("volume_basis must be an explicit provider basis")
    window = select_session_candles(candles, policy, rolling_bars)
    if not window:
        return VWAPResult(None, VOLUME_BASIS_UNAVAILABLE, policy, 0, "no candles in window")
    if any(candle.volume is None for candle in window):
        return VWAPResult(None, VOLUME_BASIS_UNAVAILABLE, policy, len(window),
                          "provider did not supply volume for every candle")
    total_volume = sum((dec(candle.volume, "volume") for candle in window), ZERO)
    if total_volume <= 0:
        return VWAPResult(None, VOLUME_BASIS_UNAVAILABLE, policy, len(window),
                          "window volume is zero")
    weighted = sum((_typical_price(candle) * dec(candle.volume, "volume") for candle in window), ZERO)
    value = safe_div(weighted, total_volume)
    if value is None:
        return VWAPResult(None, VOLUME_BASIS_UNAVAILABLE, policy, len(window), "undefined vwap")
    label = f"{volume_basis}_VWAP"
    note = ""
    if volume_basis == VOLUME_BASIS_TICK:
        note = "tick-volume proxy, not exchange traded volume"
    return VWAPResult(value, label, policy, len(window), note)
