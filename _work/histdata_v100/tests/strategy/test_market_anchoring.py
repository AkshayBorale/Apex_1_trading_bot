"""STRAT-01 / STRAT-12: snapshot anchoring and the isolated history provider."""
from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from app.market_data.models import CandleStatus, MarketCandle, QualityState
from app.strategy.engine import StrategyEngine
from app.strategy.history_provider import HistoryProviderError, MarketDataHistoryProvider
from app.strategy.market_adapter import (
    MarketDataAdapterError,
    build_context,
    series_from_engine,
)
from app.strategy.models import MarketSeries
from tests.strategy.support import (
    DEFAULT_END,
    SOURCE,
    candle,
    make_snapshot,
    metadata,
    trend_context,
)

D = Decimal
ROOT = Path(__file__).resolve().parents[2]


def frame():
    ctx = trend_context()
    return ctx.snapshot, ctx.m1, ctx.m5, ctx.profile


def with_last(series: MarketSeries, **changes) -> MarketSeries:
    last = replace(series.last, **changes)
    return MarketSeries(series.symbol, series.timeframe,
                        series.candles[:-1] + (last,), series.evaluation_time)


# ── Exact anchor identity, not timestamps ─────────────────────────────────
def test_valid_lookback_ending_at_the_exact_anchors_is_accepted():
    snapshot, m1, m5, profile = frame()
    built = build_context(snapshot, m1, m5, profile, require_eligible=True)
    assert built.m1.last == snapshot.m1
    assert built.m5.last == snapshot.m5


@pytest.mark.parametrize("changes,field", [
    ({"close": D("2010.73")}, "close"),
    ({"volume": D("101")}, "volume"),
    ({"source": "OTHER", "source_provenance": ("OTHER",)}, "source"),
    ({"price_basis": "BID"}, "price_basis"),
])
def test_same_m1_start_time_with_altered_identity_is_rejected(changes, field):
    snapshot, m1, m5, profile = frame()
    forged = with_last(m1, **changes)
    with pytest.raises(MarketDataAdapterError) as error:
        build_context(snapshot, forged, m5, profile)
    assert "M1_ANCHOR_MISMATCH" in str(error.value)
    assert field in str(error.value)


def test_altered_m5_anchor_is_rejected():
    snapshot, m1, m5, profile = frame()
    forged = with_last(m5, close=m5.last.close - D("0.01"))
    with pytest.raises(MarketDataAdapterError) as error:
        build_context(snapshot, m1, forged, profile)
    assert "M5_ANCHOR_MISMATCH" in str(error.value)


def test_stale_m1_history_does_not_end_at_the_snapshot_anchor():
    snapshot, m1, m5, profile = frame()
    stale = MarketSeries(m1.symbol, "M1", m1.candles[:-1], m1.evaluation_time)
    with pytest.raises(MarketDataAdapterError, match="M1_ANCHOR_MISMATCH"):
        build_context(snapshot, stale, m5, profile)


def test_stale_m5_history_does_not_end_at_the_snapshot_anchor():
    snapshot, m1, m5, profile = frame()
    stale = MarketSeries(m5.symbol, "M5", m5.candles[:-1], m5.evaluation_time)
    with pytest.raises(MarketDataAdapterError, match="M5_ANCHOR_MISMATCH"):
        build_context(snapshot, m1, stale, profile)


def test_missing_m5_snapshot_is_rejected_even_when_m5_is_optional():
    snapshot, m1, m5, profile = frame()
    no_m5 = replace(snapshot, m5=None, require_m5=False)
    with pytest.raises(MarketDataAdapterError, match="SNAPSHOT_M5_MISSING"):
        build_context(no_m5, m1, m5, profile)


def test_wrong_symbol_series_is_rejected():
    snapshot, _m1, _m5, profile = frame()
    other = trend_context("BTCUSD")
    with pytest.raises(MarketDataAdapterError, match="M1_SERIES_SYMBOL_MISMATCH"):
        build_context(snapshot, other.m1, other.m5, profile)


def test_wrong_timeframe_series_is_rejected():
    snapshot, _m1, m5, profile = frame()
    with pytest.raises(MarketDataAdapterError, match="M1_SERIES_TIMEFRAME_MISMATCH"):
        build_context(snapshot, m5, m5, profile)


def test_ineligible_snapshot_is_rejected_by_the_canonical_path():
    snapshot, m1, m5, profile = frame()
    degraded = replace(snapshot,
                       quality=replace(snapshot.quality, state=QualityState.DEGRADED,
                                       reasons=("REJECTED_RECORDS",),
                                       counters=(("rejected", 1),)),
                       rejections=(("rejected", 1),))
    with pytest.raises(MarketDataAdapterError, match="SNAPSHOT_QUALITY_NOT_HEALTHY"):
        build_context(degraded, m1, m5, profile, require_eligible=True)


# ── Series integrity ──────────────────────────────────────────────────────
def test_incomplete_candle_is_rejected_at_the_series_boundary():
    snapshot, m1, _m5, _profile = frame()
    last = m1.last
    incomplete = MarketCandle(
        symbol=last.symbol, timeframe="M1", open=last.open, high=last.high, low=last.low,
        close=last.close, start_time=last.start_time, end_time=last.end_time,
        source=last.source, status=CandleStatus.INCOMPLETE, volume=last.volume,
        price_basis=last.price_basis, source_provenance=last.source_provenance,
    )
    with pytest.raises(ValueError, match="SERIES_INCOMPLETE_CANDLE"):
        MarketSeries("XAUUSD", "M1", (incomplete,), m1.evaluation_time)


def test_future_candle_is_rejected():
    _snapshot, m1, _m5, _profile = frame()
    future = candle("XAUUSD", "M1", m1.last.end_time, D("2001"), D("2002"),
                    D("2000"), D("2001"))
    with pytest.raises(ValueError, match="SERIES_FUTURE_CANDLE"):
        MarketSeries("XAUUSD", "M1", m1.candles + (future,), m1.evaluation_time)


def test_duplicate_candle_is_rejected():
    _snapshot, m1, _m5, _profile = frame()
    duplicate = m1.candles + (m1.last,)
    with pytest.raises(ValueError, match="SERIES_DUPLICATE_CANDLE"):
        MarketSeries("XAUUSD", "M1", duplicate, m1.evaluation_time)


def test_unsorted_and_overlapping_candles_are_rejected():
    _snapshot, m1, _m5, _profile = frame()
    with pytest.raises(ValueError, match="SERIES_OVERLAP_OR_UNSORTED"):
        MarketSeries("XAUUSD", "M1", (m1.candles[-1], m1.candles[-2]), m1.evaluation_time)


def test_forged_context_is_never_trusted_by_the_engine():
    ctx = trend_context()
    forged = replace(ctx, m1=with_last(ctx.m1, close=ctx.m1.last.close + D("0.01")))
    result = StrategyEngine().evaluate_context(forged)
    assert result.no_trade
    assert "DATA_NOT_ELIGIBLE" in result.notes
    assert result.candidates == ()


# ── STRAT-12: isolated history provider ───────────────────────────────────
class FakeEngine:
    def __init__(self, m1=None, m5=None):
        if m1 is not None:
            self.m1 = m1
        if m5 is not None:
            self.m5 = m5


def test_provider_fails_clearly_when_the_engine_structure_changes():
    with pytest.raises(HistoryProviderError, match="HISTORY_PROVIDER_UNSUPPORTED"):
        MarketDataHistoryProvider(FakeEngine()).candles("XAUUSD", "M1", DEFAULT_END)


def test_provider_rejects_a_non_mapping_bucket():
    with pytest.raises(HistoryProviderError, match="HISTORY_PROVIDER_STRUCTURE_INVALID"):
        MarketDataHistoryProvider(FakeEngine(m1={"XAUUSD": ("not", "a", "mapping")}))\
            .candles("XAUUSD", "M1", DEFAULT_END)


def test_provider_filters_incomplete_and_future_candles():
    ctx = trend_context()
    last = ctx.m1.last
    older = ctx.m1.candles[-3]
    incomplete = replace(older, status=CandleStatus.INCOMPLETE)
    future = candle("XAUUSD", "M1", last.end_time, last.close, last.close + D("1"),
                    last.close - D("1"), last.close)
    engine = FakeEngine(m1={"XAUUSD": {
        last.start_time: last,
        incomplete.start_time: incomplete,
        future.start_time: future,
    }})
    candles = MarketDataHistoryProvider(engine).candles("XAUUSD", "M1", DEFAULT_END)
    assert candles == (last,)
    assert all(item.status is CandleStatus.COMPLETE for item in candles)


def test_provider_rejects_symbol_corruption_inside_a_bucket():
    ctx = trend_context()
    wrong = replace(ctx.m1.last, symbol="BTCUSD")
    engine = FakeEngine(m1={"XAUUSD": {wrong.start_time: wrong}})
    with pytest.raises(HistoryProviderError, match="HISTORY_PROVIDER_SYMBOL_CORRUPTION"):
        MarketDataHistoryProvider(engine).candles("XAUUSD", "M1", DEFAULT_END)


def test_series_from_engine_is_sorted_and_complete():
    ctx = trend_context()
    mapping = {item.start_time: item for item in reversed(ctx.m1.candles)}
    engine = FakeEngine(m1={"XAUUSD": mapping}, m5={"XAUUSD": {}})
    series = series_from_engine(engine, "XAUUSD", "M1", DEFAULT_END)
    starts = [item.start_time for item in series.candles]
    assert starts == sorted(starts)
    assert series.last == ctx.m1.last


def test_direct_engine_mapping_access_is_confined_to_the_provider():
    package = ROOT / "app" / "strategy"
    offenders = []
    for path in sorted(package.rglob("*.py")):
        if path.name == "history_provider.py":
            continue
        text = path.read_text(encoding="utf-8")
        if ".m1[" in text or ".m5[" in text:
            offenders.append(str(path.relative_to(ROOT)))
    assert not offenders, offenders
