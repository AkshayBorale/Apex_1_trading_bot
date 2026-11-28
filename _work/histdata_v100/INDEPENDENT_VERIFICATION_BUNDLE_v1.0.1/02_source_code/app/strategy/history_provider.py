"""Isolated history-provider boundary for the Market Data Engine (STRAT-12).

The Market Data Engine v1.0.3 publishes validated snapshots but no public
candle-history accessor.  The Strategy Engine needs a bounded completed-candle
window for indicators, swings and ranges.

**All** direct access to the engine's internal ``m1``/``m5`` mappings is
confined to :class:`MarketDataHistoryProvider` in this module.  Every other
Strategy module consumes the :class:`HistoryProvider` protocol, so a future
public foundation accessor only requires changing this file.

Safety properties:

* read-only: no engine mutation, no database write, no network access;
* every returned candle is a validated ``MarketCandle`` for the requested
  symbol and timeframe, ``CandleStatus.COMPLETE`` and ending at or before the
  cutoff;
* a changed internal structure fails loudly with :class:`HistoryProviderError`
  rather than silently returning incomplete or substituted history.
"""
from __future__ import annotations

from datetime import datetime
from typing import Iterable, Optional, Protocol, Tuple, runtime_checkable

from ..market_data.clock import require_utc
from ..market_data.models import CandleStatus, MarketCandle

TIMEFRAMES = ("M1", "M5")


class HistoryProviderError(ValueError):
    """Raised when a history source cannot supply trustworthy candles."""


@runtime_checkable
class HistoryProvider(Protocol):
    """Published read-only shape the Strategy Engine depends on."""

    def candles(self, symbol: str, timeframe: str, evaluation_time: datetime,
                limit: Optional[int] = None) -> Tuple[MarketCandle, ...]:
        ...


class MarketDataHistoryProvider:
    """Read-only view over one ``MarketDataEngine`` instance.

    This is the *only* place in ``app/strategy`` that knows the engine stores
    completed candles in ``engine.m1[symbol]`` / ``engine.m5[symbol]``.
    """

    _ATTRIBUTE = {"M1": "m1", "M5": "m5"}

    def __init__(self, engine):
        if engine is None:
            raise HistoryProviderError("HISTORY_PROVIDER_ENGINE_REQUIRED")
        self._engine = engine

    def candles(self, symbol: str, timeframe: str, evaluation_time: datetime,
                limit: Optional[int] = None) -> Tuple[MarketCandle, ...]:
        if type(symbol) is not str or not symbol:
            raise HistoryProviderError("HISTORY_PROVIDER_SYMBOL_REQUIRED")
        if timeframe not in TIMEFRAMES:
            raise HistoryProviderError("HISTORY_PROVIDER_TIMEFRAME_INVALID")
        try:
            cutoff = require_utc(evaluation_time)
        except (TypeError, ValueError) as exc:
            raise HistoryProviderError(
                "HISTORY_PROVIDER_EVALUATION_TIME_NOT_UTC") from exc
        if limit is not None and (type(limit) is not int or limit <= 0):
            raise HistoryProviderError("HISTORY_PROVIDER_LIMIT_INVALID")

        bucket = self._bucket(symbol, timeframe)
        if not hasattr(bucket, "values"):
            raise HistoryProviderError(
                f"HISTORY_PROVIDER_STRUCTURE_INVALID: {timeframe} bucket is not a mapping")

        collected = []
        for item in bucket.values():
            if not isinstance(item, MarketCandle):
                # The engine stores an in-progress tick bucket in the same map.
                continue
            if item.symbol != symbol:
                raise HistoryProviderError(
                    f"HISTORY_PROVIDER_SYMBOL_CORRUPTION: {item.symbol!r} in {symbol!r} bucket")
            if item.timeframe != timeframe:
                raise HistoryProviderError(
                    f"HISTORY_PROVIDER_TIMEFRAME_CORRUPTION: {item.timeframe!r} in {timeframe!r} bucket")
            if item.status is not CandleStatus.COMPLETE:
                continue  # incomplete candles are never exposed
            try:
                end_time = require_utc(item.end_time)
            except (TypeError, ValueError) as exc:
                raise HistoryProviderError(
                    "HISTORY_PROVIDER_TIMESTAMP_NOT_UTC") from exc
            if end_time > cutoff:
                continue  # no future candle may be visible
            collected.append(item)

        collected.sort(key=lambda candle: candle.start_time)
        seen = set()
        for candle in collected:
            start = require_utc(candle.start_time)
            if start in seen:
                raise HistoryProviderError("HISTORY_PROVIDER_DUPLICATE_CANDLE")
            seen.add(start)
        if limit is not None:
            collected = collected[-limit:]
        return tuple(collected)

    def _bucket(self, symbol: str, timeframe: str) -> Iterable:
        attribute = self._ATTRIBUTE[timeframe]
        mapping = getattr(self._engine, attribute, None)
        if mapping is None:
            raise HistoryProviderError(
                f"HISTORY_PROVIDER_UNSUPPORTED: market data engine does not expose {attribute!r}")
        if not hasattr(mapping, "get"):
            raise HistoryProviderError(
                f"HISTORY_PROVIDER_STRUCTURE_INVALID: {attribute!r} is not a mapping")
        return mapping.get(symbol, {})


def series_candles(provider: HistoryProvider, symbol: str, timeframe: str,
                   evaluation_time: datetime) -> Tuple[MarketCandle, ...]:
    """Provider-agnostic entry point; validates the protocol result."""
    if not isinstance(provider, HistoryProvider):
        raise HistoryProviderError("HISTORY_PROVIDER_PROTOCOL_REQUIRED")
    candles = provider.candles(symbol, timeframe, evaluation_time)
    return tuple(candles)


__all__ = [
    "HistoryProvider",
    "HistoryProviderError",
    "MarketDataHistoryProvider",
    "TIMEFRAMES",
    "series_candles",
]
