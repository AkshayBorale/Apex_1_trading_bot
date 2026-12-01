"""Focused regression coverage for timestamp authority and quality precedence."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.market_data import (
    CandleStatus, MarketCandle, MarketDataEngine, MarketTick, QualityState, SymbolMetadata,
)
from app.market_data.config import MarketDataConfig
from app.market_data.engine import HistoricalReplay
from app.market_data.providers import CSVMarketDataProvider

T = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


def make_tick(source_time, received_at=None, spread="0.0002"):
    return MarketTick("EURUSD", Decimal("1.1000"), Decimal("1.1000") + Decimal(spread),
                      source_time, "CSV_LOCAL", received_at=received_at)


def make_engine(*, clock=lambda: T, skew=2, metadata=True, reject=Decimal("100"), m5=True):
    engine = MarketDataEngine(MarketDataConfig(
        ("EURUSD",), clock_skew_seconds=skew, spread_reject_ticks=reject,
        spread_warning_ticks=Decimal("1"), require_m5=m5,
    ), clock=clock)
    if metadata:
        engine.set_metadata(SymbolMetadata(
            "EURUSD", "EURUSD", "EUR", "USD", "USD", Decimal("100000"),
            Decimal("0.0001"), Decimal("1"), 4, Decimal("0.01"),
            Decimal("100"), Decimal("0.01"), "FOREX", "FULL", "FIXTURE", T,
        ))
    return engine


@pytest.mark.parametrize("received_at", [None, T + timedelta(days=1), T - timedelta(days=1)])
def test_live_future_tick_uses_engine_clock_only(received_at):
    engine = make_engine(clock=lambda: T, skew=1, m5=False)
    assert engine.ingest_tick(make_tick(T + timedelta(seconds=2), received_at))[1] == "FUTURE_TIMESTAMP"
    # Invalid provider time must not move diagnostics into the future.
    assert engine.rejection_events["EURUSD"] == [(T, "FUTURE_TIMESTAMP")]
    assert engine.counter_events["EURUSD"] == [
        (T, "received"), (T, "future_timestamp"), (T, "rejected"),
    ]


@pytest.mark.parametrize("future_part", ["start", "end"])
def test_live_future_candle_diagnostics_use_engine_clock(future_part):
    engine = make_engine(clock=lambda: T, skew=0, m5=False)
    start = T + timedelta(minutes=1) if future_part == "start" else T
    end = start + timedelta(minutes=1)
    candle = MarketCandle(
        "EURUSD", "M1", Decimal("1.1000"), Decimal("1.1002"), Decimal("1.0998"),
        Decimal("1.1001"), start, end, "CSV_LOCAL", CandleStatus.COMPLETE,
    )
    assert engine.ingest_candle_live(candle) == (False, "FUTURE_TIMESTAMP")
    assert engine.rejection_events["EURUSD"] == [(T, "FUTURE_TIMESTAMP")]
    assert engine.counter_events["EURUSD"] == [(T, "rejected")]


def test_replay_future_check_uses_explicit_virtual_clock_and_historical_replay_passes():
    engine = make_engine(clock=lambda: T - timedelta(days=365), skew=0, m5=False)
    assert engine.ingest_replay_tick(make_tick(T + timedelta(seconds=1)), T)[1] == "FUTURE_TIMESTAMP"
    old = make_tick(datetime(2000, 1, 1, tzinfo=timezone.utc))
    replay = HistoricalReplay((old,), start=old.source_timestamp, end=old.source_timestamp)
    assert replay.step(engine)[0]


def test_live_tick_accepts_configured_skew_and_rejects_excess_skew():
    engine = make_engine(clock=lambda: T, skew=2, m5=False)
    assert engine.ingest_tick(make_tick(T + timedelta(seconds=2)))[0]
    engine = make_engine(clock=lambda: T, skew=2, m5=False)
    assert engine.ingest_tick(make_tick(T + timedelta(seconds=3)))[1] == "FUTURE_TIMESTAMP"


def _candle_csv(path, timeframe, start, end):
    path.write_text(
        "symbol,timeframe,open,high,low,close,start_time,end_time,status\n"
        f"EURUSD,{timeframe},1,1.2,0.9,1.1,{start.isoformat()},{end.isoformat()},COMPLETE\n",
        encoding="utf-8",
    )
    return path


@pytest.mark.parametrize("timeframe,duration", [("M1", 1), ("M5", 5)])
@pytest.mark.parametrize("future_part", ["start", "end"])
def test_csv_candles_reject_future_start_and_end_with_row_reason(tmp_path, timeframe, duration, future_part):
    future_start = T + timedelta(minutes=duration) if future_part == "start" else T - timedelta(minutes=duration)
    future_end = future_start + timedelta(minutes=duration)
    reference = T if future_part == "start" else T - timedelta(seconds=3)
    provider = CSVMarketDataProvider(
        _candle_csv(tmp_path / "future.csv", timeframe, future_start, future_end), "candle",
        clock=lambda: reference, clock_skew_seconds=2,
    ).load()
    assert provider.candles() == ()
    assert provider.rejected == [(2, "FUTURE_TIMESTAMP")]


@pytest.mark.parametrize("timeframe,duration", [("M1", 1), ("M5", 5)])
def test_csv_candles_accept_historical_and_permitted_skew(tmp_path, timeframe, duration):
    historical_start = T - timedelta(days=1)
    historical_end = historical_start + timedelta(minutes=duration)
    old_provider = CSVMarketDataProvider(
        _candle_csv(tmp_path / f"old_{timeframe}.csv", timeframe, historical_start, historical_end),
        "candle", clock=lambda: T,
    ).load()
    assert len(old_provider.candles()) == 1 and not old_provider.rejected

    start = T - timedelta(minutes=duration)
    end = T
    skew_provider = CSVMarketDataProvider(
        _candle_csv(tmp_path / f"skew_{timeframe}.csv", timeframe, start, end),
        "candle", clock=lambda: T - timedelta(seconds=1), clock_skew_seconds=2,
    ).load()
    assert len(skew_provider.candles()) == 1 and not skew_provider.rejected


def test_csv_explicit_replay_clock_allows_historical_virtual_timeline(tmp_path):
    start = T + timedelta(days=100)
    end = start + timedelta(minutes=1)
    provider = CSVMarketDataProvider(
        _candle_csv(tmp_path / "replay.csv", "M1", start, end), "candle",
        clock=lambda: T, clock_skew_seconds=0,
    ).load(replay_clock=end)
    assert len(provider.candles()) == 1 and not provider.rejected


def test_quality_missing_metadata_and_candles_resolves_to_invalid_with_all_reasons():
    quality = make_engine(metadata=False).quality_at_replay_time("EURUSD", T)
    assert quality.state == QualityState.INVALID
    assert {"MISSING_METADATA", "MISSING_TICK", "MISSING_M1", "MISSING_M5"} <= set(quality.reasons)


def test_quality_invalid_metadata_and_data_gap_keeps_invalid_and_gap_reason():
    engine = make_engine(metadata=False)
    engine.gaps["EURUSD"].append("M1_GAP")
    quality = engine.quality_at_replay_time("EURUSD", T)
    assert quality.state == QualityState.INVALID
    assert {"MISSING_METADATA", "M1_GAP", "MISSING_M1"} <= set(quality.reasons)


def test_quality_spread_rejection_and_missing_m1_resolves_to_invalid():
    engine = make_engine(reject=Decimal("5"), m5=False)
    engine.ingest_tick(make_tick(T, spread="0.0006"))
    quality = engine.quality_at_replay_time("EURUSD", T)
    assert quality.state == QualityState.INVALID
    assert {"SPREAD_REJECTED", "MISSING_M1"} <= set(quality.reasons)


def test_recovery_required_remains_explicit_when_data_is_stale():
    engine = make_engine(clock=lambda: T + timedelta(days=1), m5=False)
    engine.ingest_tick(make_tick(T))
    engine.mark_recovery_required("EURUSD")
    quality = engine.quality_at_replay_time("EURUSD", T + timedelta(days=1))
    assert quality.state == QualityState.RECOVERY_REQUIRED
    assert {"RECOVERY_REQUIRED", "STALE_TICK", "MISSING_M1"} <= set(quality.reasons)


def test_multiple_quality_failures_preserve_reasons_and_choose_highest_severity():
    engine = make_engine(metadata=False)
    engine.gaps["EURUSD"].extend(["TICK_GAP", "M1_GAP"])
    engine.counters["EURUSD"]["rejected"] = 1
    quality = engine.quality_at_replay_time("EURUSD", T)
    assert quality.state == QualityState.INVALID
    assert {"MISSING_METADATA", "MISSING_M1", "MISSING_M5", "TICK_GAP",
            "M1_GAP", "REJECTED_RECORDS"} <= set(quality.reasons)
