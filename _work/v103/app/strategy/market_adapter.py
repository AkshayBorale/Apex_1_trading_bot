"""Read-only adapter between the Market Data Engine and the Strategy Engine.

Two independent responsibilities live here:

1. **History access (STRAT-12).**  ``MarketDataEngine`` exposes validated
   snapshots but no public candle-history accessor.  Direct access to its
   internal completed-candle mappings is confined to
   :mod:`app.strategy.history_provider`; this module only consumes that
   provider.

2. **Snapshot anchoring (STRAT-01).**  A timestamp is not candle identity.
   The last supplied M1 and M5 candles must be *exactly* the snapshot's own
   validated candles — every identity field, not just the start time — and a
   canonical context requires a strategy-eligible, HEALTHY snapshot with both
   timeframes present.

No Market Data Engine internals are modified and no network/broker access is
possible from this module.
"""
from __future__ import annotations

from datetime import datetime
from typing import Iterable, Optional, Tuple

from ..market_data.clock import require_utc
from ..market_data.models import CandleStatus, MarketCandle, MarketSnapshot, QualityState
from .config import SymbolProfile
from .history_provider import (
    HistoryProviderError,
    MarketDataHistoryProvider,
    series_candles,
)
from .indicators.builder import build_indicator_snapshot
from .models import MarketSeries, StrategyContext
from .regime.regime_detector import detect_regime


class MarketDataAdapterError(ValueError):
    """Raised when supplied market data cannot form a trustworthy context."""


_ANCHOR_FIELDS = (
    "symbol", "timeframe", "open", "high", "low", "close", "volume",
    "start_time", "end_time", "status", "price_basis", "source",
    "source_provenance",
)


def _require_utc(value, label: str) -> datetime:
    try:
        return require_utc(value)
    except (TypeError, ValueError) as exc:
        raise MarketDataAdapterError(f"{label}_NOT_UTC") from exc


def _validate_series_shape(series: MarketSeries, snapshot: MarketSnapshot,
                           label: str) -> None:
    expected_timeframe = "M1" if label == "M1" else "M5"
    if series.timeframe != expected_timeframe:
        raise MarketDataAdapterError(f"{label}_SERIES_TIMEFRAME_MISMATCH")
    if series.symbol != snapshot.symbol:
        raise MarketDataAdapterError(f"{label}_SERIES_SYMBOL_MISMATCH")
    if not series.candles:
        raise MarketDataAdapterError(f"{label}_SERIES_EMPTY")
    if series.evaluation_time != snapshot.snapshot_timestamp:
        raise MarketDataAdapterError(f"{label}_SERIES_EVALUATION_TIME_MISMATCH")
    for candle in series.candles:
        if candle.status is not CandleStatus.COMPLETE:
            raise MarketDataAdapterError(f"{label}_SERIES_INCOMPLETE_CANDLE")
        if candle.end_time > snapshot.snapshot_timestamp:
            raise MarketDataAdapterError(f"{label}_SERIES_FUTURE_CANDLE")


def anchor_mismatch(series: MarketSeries, anchor: MarketCandle) -> Tuple[str, ...]:
    """Return the identity fields that disagree between a series end and its anchor.

    An empty tuple means the supplied candle *is* the snapshot's validated
    candle.  Comparing timestamps alone would let a caller submit different
    OHLC, volume or provenance under a valid timestamp.
    """
    last = series.last
    if last is None:
        return ("MISSING",)
    return tuple(field for field in _ANCHOR_FIELDS if getattr(last, field) != getattr(anchor, field))


def validate_anchor(series: MarketSeries, anchor: MarketCandle, label: str) -> None:
    mismatched = anchor_mismatch(series, anchor)
    if mismatched:
        raise MarketDataAdapterError(
            f"{label}_ANCHOR_MISMATCH: " + ",".join(mismatched))


def _validate_snapshot_envelope(snapshot: MarketSnapshot, require_eligible: bool) -> None:
    if not isinstance(snapshot, MarketSnapshot):
        raise MarketDataAdapterError("SNAPSHOT_REQUIRED")
    if snapshot.metadata is None:
        raise MarketDataAdapterError("SNAPSHOT_METADATA_MISSING")
    if snapshot.metadata.canonical_symbol != snapshot.symbol:
        raise MarketDataAdapterError("SNAPSHOT_METADATA_SYMBOL_MISMATCH")
    _require_utc(snapshot.snapshot_timestamp, "SNAPSHOT_TIMESTAMP")
    if snapshot.m1 is None:
        raise MarketDataAdapterError("SNAPSHOT_M1_MISSING")
    if snapshot.m5 is None:
        raise MarketDataAdapterError("SNAPSHOT_M5_MISSING")
    if require_eligible:
        if snapshot.quality.state is not QualityState.HEALTHY:
            raise MarketDataAdapterError("SNAPSHOT_QUALITY_NOT_HEALTHY")
        if not snapshot.strategy_eligible:
            raise MarketDataAdapterError("SNAPSHOT_NOT_STRATEGY_ELIGIBLE")


def build_context(snapshot: MarketSnapshot, m1: MarketSeries, m5: MarketSeries,
                  profile: SymbolProfile, require_eligible: bool = False
                  ) -> StrategyContext:
    """Validate anchors and rebuild every derived value from validated candles.

    ``require_eligible`` is False for explicit replay/test series injection and
    True for every engine entry point: an ineligible snapshot can produce a
    diagnostic NO_TRADE but never a trade context.
    """
    _validate_snapshot_envelope(snapshot, require_eligible)
    if not isinstance(profile, SymbolProfile):
        raise MarketDataAdapterError("SYMBOL_PROFILE_REQUIRED")
    if profile.symbol != snapshot.symbol:
        raise MarketDataAdapterError("PROFILE_SYMBOL_MISMATCH")
    if not isinstance(m1, MarketSeries) or not isinstance(m5, MarketSeries):
        raise MarketDataAdapterError("MARKET_SERIES_REQUIRED")
    _validate_series_shape(m1, snapshot, "M1")
    _validate_series_shape(m5, snapshot, "M5")
    validate_anchor(m1, snapshot.m1, "M1")
    validate_anchor(m5, snapshot.m5, "M5")

    m1_indicators = build_indicator_snapshot(m1, profile)
    m5_indicators = build_indicator_snapshot(m5, profile)
    regime = detect_regime(m5_indicators, m1_indicators, m5.candles, profile)
    return StrategyContext(
        symbol=snapshot.symbol,
        snapshot=snapshot,
        m1=m1,
        m5=m5,
        m1_indicators=m1_indicators,
        m5_indicators=m5_indicators,
        regime=regime,
        profile=profile,
        metadata=snapshot.metadata,
    )


def series_from_engine(engine, symbol: str, timeframe: str, evaluation_time: datetime,
                       limit: Optional[int] = None) -> MarketSeries:
    """Immutable completed-candle window ending at or before ``evaluation_time``."""
    if timeframe not in ("M1", "M5"):
        raise MarketDataAdapterError("TIMEFRAME_MUST_BE_M1_OR_M5")
    try:
        cutoff = require_utc(evaluation_time)
    except (TypeError, ValueError) as exc:
        raise MarketDataAdapterError("EVALUATION_TIME_NOT_UTC") from exc
    try:
        candles = MarketDataHistoryProvider(engine).candles(
            symbol, timeframe, cutoff, limit)
    except HistoryProviderError as exc:
        raise MarketDataAdapterError(str(exc)) from exc
    try:
        return MarketSeries(symbol=symbol, timeframe=timeframe,
                            candles=tuple(candles), evaluation_time=cutoff)
    except ValueError as exc:
        raise MarketDataAdapterError(str(exc)) from exc


def context_from_engine(engine, snapshot: MarketSnapshot, profile: SymbolProfile,
                        m1_limit: Optional[int] = None,
                        m5_limit: Optional[int] = None,
                        require_eligible: bool = False) -> StrategyContext:
    m1 = series_from_engine(engine, snapshot.symbol, "M1", snapshot.snapshot_timestamp, m1_limit)
    m5 = series_from_engine(engine, snapshot.symbol, "M5", snapshot.snapshot_timestamp, m5_limit)
    return build_context(snapshot, m1, m5, profile, require_eligible=require_eligible)


def context_from_series(snapshot: MarketSnapshot, m1_candles: Iterable[MarketCandle],
                        m5_candles: Iterable[MarketCandle], profile: SymbolProfile,
                        require_eligible: bool = False) -> StrategyContext:
    """Offline/fixture entry point using explicit completed candles.

    Input order and duplicates are *validated*, never sorted into apparent
    validity: ``MarketSeries`` rejects unsorted, overlapping or duplicate
    candles.
    """
    cutoff = snapshot.snapshot_timestamp
    try:
        m1 = MarketSeries(snapshot.symbol, "M1", tuple(m1_candles), cutoff)
        m5 = MarketSeries(snapshot.symbol, "M5", tuple(m5_candles), cutoff)
    except ValueError as exc:
        raise MarketDataAdapterError(str(exc)) from exc
    return build_context(snapshot, m1, m5, profile, require_eligible=require_eligible)


__all__ = [
    "MarketDataAdapterError", "anchor_mismatch", "build_context", "context_from_engine",
    "context_from_series", "series_from_engine", "validate_anchor",
]
