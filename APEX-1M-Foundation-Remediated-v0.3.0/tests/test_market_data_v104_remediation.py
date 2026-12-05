"""Public API regressions for final Market Data findings MD-21 through MD-26."""
import sqlite3
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.market_data import (
    CandleStatus, DataQuality, HistoricalReplay, MarketCandle, MarketDataConfig,
    MarketDataEngine, MarketSnapshot, MarketTick, MetadataHistoryLoadResult,
    QualityState, SpreadMetrics, SymbolMetadata,
)
from app.market_data.providers import CSVMarketDataProvider
from app.market_data.repository import MarketDataRepository

T = datetime(2026, 2, 2, 12, 0, tzinfo=timezone.utc)


class FixedClock:
    def __init__(self, value):
        self.value = value
        self.calls = 0

    def now(self):
        self.calls += 1
        return self.value


def metadata(*, version="1", effective=T - timedelta(days=1), tick_size=Decimal("0.00001"), broker="EURUSD", canonical="EURUSD", digits=5):
    return SymbolMetadata(
        broker, canonical, "EUR", "USD", "USD", Decimal("100000"), tick_size,
        Decimal("1.25"), digits, Decimal("0.01"), Decimal("100"), Decimal("0.01"),
        "FOREX", "FULL", "SPEC_FEED", effective, "USD", version,
    )


def tick(at, *, symbol="EURUSD", sequence=1, source="CSV_LOCAL", bid=Decimal("1.10000"), ask=Decimal("1.10002")):
    return MarketTick(symbol, bid, ask, at, source, sequence)


def candle(timeframe="M1", *, status=CandleStatus.COMPLETE, start=T, end=None, source="CSV_LOCAL"):
    end = end or start + (timedelta(minutes=1) if timeframe == "M1" else timedelta(minutes=5))
    return MarketCandle("EURUSD", timeframe, Decimal("1.10000"), Decimal("1.10002"),
                        Decimal("1.09998"), Decimal("1.10001"), start, end, source, status)


def healthy_snapshot(**overrides):
    tick_value = tick(T + timedelta(minutes=4, seconds=59))
    m1 = candle(start=T + timedelta(minutes=4))
    m5 = candle("M5")
    values = dict(
        symbol="EURUSD", tick=tick_value, m1=m1, m5=m5,
        metadata=metadata(), quality=DataQuality("EURUSD", QualityState.HEALTHY),
        source="CSV_LOCAL", snapshot_timestamp=T + timedelta(minutes=5),
        last_successful_update=tick_value.source_timestamp,
        spread=SpreadMetrics(Decimal("0.00002"), Decimal("2"), Decimal("2"), "SPREAD_NORMAL", "USD"),
        source_provenance=("CSV_LOCAL", "SPEC_FEED"), metadata_version="1",
        require_m5=True,
    )
    values.update(overrides)
    return MarketSnapshot(**values)


def test_md21_custom_clock_controls_live_legacy_and_spread_apis():
    clock = FixedClock(T + timedelta(minutes=10))
    config = MarketDataConfig(
        ("EURUSD",), tick_stale_seconds=30, candle_stale_seconds=30,
        clock_skew_seconds=0, require_m5=False,
        spread_warning_ticks=Decimal("10"), spread_reject_ticks=Decimal("100"),
    )
    engine = MarketDataEngine(config, clock=clock)
    engine.set_metadata(metadata(version="old", effective=T - timedelta(minutes=10), tick_size=Decimal("0.0001")))
    engine.set_metadata(metadata(version="new", effective=T + timedelta(minutes=5), tick_size=Decimal("0.00001")))
    engine.ingest_tick(tick(T, sequence=1, bid=Decimal("1.1000"), ask=Decimal("1.1002")))
    old_aligned_m1 = MarketCandle("EURUSD", "M1", Decimal("1.1000"), Decimal("1.1000"),
                                  Decimal("1.1000"), Decimal("1.1000"), T, T + timedelta(minutes=1),
                                  "CSV_LOCAL", CandleStatus.COMPLETE)
    engine.ingest_candle_live(old_aligned_m1)

    assert engine.quality_live("EURUSD").state == QualityState.STALE
    assert engine.quality("EURUSD").state == QualityState.STALE
    assert not engine.snapshot_live("EURUSD").strategy_eligible
    assert not engine.snapshot("EURUSD").strategy_eligible
    for operation in (engine.quality, engine.snapshot, engine.spread):
        with pytest.raises(ValueError, match="caller time is not accepted"):
            operation("EURUSD", T)
    with pytest.raises(ValueError, match="caller time is not accepted"):
        engine.complete_candles(T)

    # The live spread is evaluated with current engine metadata, not a backdated reference.
    fresh = MarketDataEngine(config, clock=clock)
    fresh.set_metadata(metadata(version="old", effective=T - timedelta(minutes=10), tick_size=Decimal("0.0001")))
    fresh.set_metadata(metadata(version="new", effective=T + timedelta(minutes=5), tick_size=Decimal("0.00001")))
    fresh.ingest_tick(tick(T + timedelta(minutes=6), sequence=1))
    assert fresh.spread_live("EURUSD")["spread_ticks"] == Decimal("2")
    with pytest.raises(ValueError, match="spread_at_replay_time"):
        fresh.spread("EURUSD", T + timedelta(minutes=4))
    assert fresh.spread_at_replay_time("EURUSD", T + timedelta(minutes=6))["spread_ticks"] == Decimal("2")


def test_md21_future_caller_completion_rejected_and_replay_does_not_change_live_clock():
    clock = FixedClock(T + timedelta(seconds=59))
    engine = MarketDataEngine(MarketDataConfig(("EURUSD",), clock_skew_seconds=0, require_m5=False), clock=clock)
    engine.set_metadata(metadata())
    assert engine.ingest_tick(tick(T + timedelta(seconds=10)))[0]
    with pytest.raises(ValueError, match="caller time is not accepted"):
        engine.complete_candles(T + timedelta(minutes=1))
    assert not isinstance(engine.m1["EURUSD"][T], MarketCandle)

    before = clock.calls
    replay_quality = engine.quality_at_replay_time("EURUSD", T + timedelta(minutes=1))
    replay_snapshot = engine.snapshot_at_replay_time("EURUSD", T + timedelta(minutes=1))
    engine.complete_candles_at_replay_time(T + timedelta(minutes=1))
    assert replay_quality.state != QualityState.HEALTHY
    assert replay_snapshot.mode.value == "REPLAY"
    assert clock.calls == before
    assert engine.quality_live("EURUSD").state == QualityState.STALE
    assert engine.clock.now() == clock.value


def test_md21_future_tick_within_ingest_skew_is_not_used_by_live_quality():
    clock = FixedClock(T)
    engine = MarketDataEngine(MarketDataConfig(
        ("EURUSD",), clock_skew_seconds=2, require_m5=False,
    ), clock=clock)
    engine.set_metadata(metadata())
    future_tick = tick(T + timedelta(seconds=2))
    assert engine.ingest_tick(future_tick)[0]
    assert engine.quality_live("EURUSD").state == QualityState.INCOMPLETE
    assert engine.snapshot_live("EURUSD").tick is None
    clock.value = T + timedelta(seconds=2)
    assert engine.snapshot_live("EURUSD").tick == future_tick


def test_md22_valid_public_snapshot_and_explicit_m5_policy():
    assert healthy_snapshot().strategy_eligible
    with pytest.raises(ValueError, match="HEALTHY_SNAPSHOT_MISSING_REQUIRED_COMPONENT"):
        healthy_snapshot(m5=None)
    with pytest.raises(ValueError, match="SNAPSHOT_QUALITY_EVIDENCE_MISMATCH"):
        healthy_snapshot(tick=tick(T), last_successful_update=T)
    stale_quality = DataQuality("EURUSD", QualityState.STALE, ("STALE_M1", "STALE_M5"))
    stale_m1 = healthy_snapshot(tick=tick(T + timedelta(minutes=7, seconds=30)),
                                last_successful_update=T + timedelta(minutes=7, seconds=30),
                                quality=stale_quality,
                                snapshot_timestamp=T + timedelta(minutes=8, seconds=1),
                                tick_stale_seconds=300, candle_stale_seconds=180)
    assert not stale_m1.strategy_eligible
    with pytest.raises(ValueError, match="SNAPSHOT_QUALITY_EVIDENCE_MISMATCH"):
        healthy_snapshot(tick=tick(T + timedelta(minutes=7, seconds=30)),
                         last_successful_update=T + timedelta(minutes=7, seconds=30),
                         snapshot_timestamp=T + timedelta(minutes=8, seconds=1),
                         tick_stale_seconds=300, candle_stale_seconds=180)


def test_md22_rejects_wrong_or_incomplete_timeframe_fields():
    wrong_m1 = candle("M5")
    with pytest.raises(ValueError, match="SNAPSHOT_M1_TIMEFRAME_MISMATCH"):
        healthy_snapshot(m1=wrong_m1)
    with pytest.raises(ValueError, match="SNAPSHOT_M1_INCOMPLETE"):
        healthy_snapshot(m1=candle(status=CandleStatus.INCOMPLETE))
    with pytest.raises(ValueError, match="SNAPSHOT_M5_INCOMPLETE"):
        healthy_snapshot(m5=candle("M5", status=CandleStatus.INCOMPLETE))


def test_md22_rejects_future_completed_candle_and_invalid_evaluation_times():
    with pytest.raises(ValueError, match="SNAPSHOT_M1_AFTER_EVALUATION"):
        healthy_snapshot(tick=tick(T), last_successful_update=T,
                         snapshot_timestamp=T + timedelta(seconds=30), m5=None, require_m5=False,
                         source_provenance=("CSV_LOCAL", "SPEC_FEED"))
    with pytest.raises(ValueError, match="timezone-aware"):
        healthy_snapshot(snapshot_timestamp=datetime(2026, 2, 2, 12, 5))
    with pytest.raises(ValueError, match="INVALID_TIMESTAMP"):
        candle(start=datetime(2026, 2, 2, 12, 0))


def test_md22_quality_rejections_gaps_and_provenance_must_match_evidence():
    with pytest.raises(ValueError, match="SNAPSHOT_QUALITY_COUNTER_MISMATCH"):
        healthy_snapshot(rejections=(("rejected", 1),))
    with pytest.raises(ValueError, match="SNAPSHOT_GAP_QUALITY_MISMATCH"):
        healthy_snapshot(gaps=("M1_GAP",))
    with pytest.raises(ValueError, match="invalid snapshot gap"):
        healthy_snapshot(gaps=("UNRELATED_GAP",))
    with pytest.raises(ValueError, match="SNAPSHOT_PROVENANCE_MISMATCH"):
        healthy_snapshot(source_provenance=())
    with pytest.raises(ValueError, match="SNAPSHOT_PROVENANCE_MISMATCH"):
        healthy_snapshot(source_provenance=("CSV_LOCAL", "SPEC_FEED", "UNRELATED_FAKE_SOURCE"))
    with pytest.raises(ValueError, match="SNAPSHOT_PROVENANCE_MISMATCH"):
        healthy_snapshot(source_provenance=("UNRELATED_FAKE_SOURCE",))
    with pytest.raises(ValueError, match="duplicate source provenance"):
        healthy_snapshot(source_provenance=("CSV_LOCAL", "CSV_LOCAL", "SPEC_FEED"))


def test_md23_csv_sequence_state_survives_missing_values_and_rejections(tmp_path):
    path = tmp_path / "missing-sequences.csv"
    path.write_text(
        "timestamp,symbol,bid,ask,sequence\n"
        f"{T.isoformat()},EURUSD,1.10000,1.10002,10\n"
        f"{(T + timedelta(seconds=1)).isoformat()},EURUSD,1.10000,1.10002,\n"
        f"{(T + timedelta(seconds=2)).isoformat()},EURUSD,1.10000,1.10002,1\n"
        f"{(T + timedelta(seconds=3)).isoformat()},EURUSD,1.10000,1.10002,11\n",
        encoding="utf-8",
    )
    provider = CSVMarketDataProvider(path, "tick", clock=FixedClock(T + timedelta(seconds=3))).load()
    assert [item.source_sequence for item in provider.ticks()] == [10, None, 11]
    assert provider.rejected == [(4, "OUT_OF_ORDER_SEQUENCE")]


def test_md23_csv_accepts_increment_after_missing_but_rejects_duplicate_sequence(tmp_path):
    accepted = tmp_path / "accepted.csv"
    accepted.write_text(
        "timestamp,symbol,bid,ask,sequence\n"
        f"{T.isoformat()},EURUSD,1.10000,1.10002,10\n"
        f"{(T + timedelta(seconds=1)).isoformat()},EURUSD,1.10000,1.10002,\n"
        f"{(T + timedelta(seconds=2)).isoformat()},EURUSD,1.10000,1.10002,11\n",
        encoding="utf-8",
    )
    good = CSVMarketDataProvider(accepted, "tick", clock=FixedClock(T + timedelta(seconds=2))).load()
    assert len(good.ticks()) == 3 and not good.rejected
    duplicate = tmp_path / "duplicate.csv"
    duplicate.write_text(
        "timestamp,symbol,bid,ask,sequence\n"
        f"{T.isoformat()},EURUSD,1.10000,1.10002,10\n"
        f"{(T + timedelta(seconds=1)).isoformat()},EURUSD,1.10000,1.10002,\n"
        f"{(T + timedelta(seconds=2)).isoformat()},EURUSD,1.10000,1.10002,10\n",
        encoding="utf-8",
    )
    bad = CSVMarketDataProvider(duplicate, "tick", clock=FixedClock(T + timedelta(seconds=2))).load()
    assert len(bad.ticks()) == 2 and bad.rejected == [(4, "DUPLICATE_TICK")]


def test_md23_csv_sequence_and_timestamp_state_isolated_per_symbol(tmp_path):
    path = tmp_path / "streams.csv"
    path.write_text(
        "timestamp,symbol,bid,ask,sequence\n"
        f"{T.isoformat()},EURUSD,1.10000,1.10002,10\n"
        f"{T.isoformat()},USDJPY,150.000,150.002,1\n"
        f"{(T + timedelta(seconds=1)).isoformat()},EURUSD,1.10000,1.10002,\n"
        f"{(T + timedelta(seconds=2)).isoformat()},USDJPY,150.000,150.002,2\n"
        f"{(T - timedelta(seconds=1)).isoformat()},EURUSD,1.10000,1.10002,11\n"
        f"{(T + timedelta(seconds=3)).isoformat()},EURUSD,1.10000,1.10002,11\n",
        encoding="utf-8",
    )
    provider = CSVMarketDataProvider(path, "tick", clock=FixedClock(T + timedelta(seconds=3))).load()
    assert [(item.symbol, item.source_sequence) for item in provider.ticks()] == [
        ("EURUSD", 10), ("USDJPY", 1), ("EURUSD", None), ("USDJPY", 2), ("EURUSD", 11),
    ]
    assert provider.rejected == [(6, "OUT_OF_ORDER_TICK")]


def test_md24_persists_and_reopens_complete_metadata_history_and_replay(tmp_path):
    db_path = tmp_path / "versions.db"
    rows = (
        metadata(version="v1", effective=T - timedelta(minutes=2), tick_size=Decimal("0.0001")),
        metadata(version="v2", effective=T, tick_size=Decimal("0.00001")),
        metadata(version="v3", effective=T + timedelta(minutes=2), tick_size=Decimal("0.0000100")),
    )
    conn = sqlite3.connect(str(db_path))
    repository = MarketDataRepository(conn)
    for item in rows:
        repository.save_metadata(item)
    conn.commit()
    conn.close()

    conn = sqlite3.connect(str(db_path))
    repository = MarketDataRepository(conn)
    history = repository.load_metadata_versions("EURUSD")
    assert isinstance(history, MetadataHistoryLoadResult) and history.ok
    assert history.versions == rows
    assert [item.version for item in history.metadata] == ["v1", "v2", "v3"]
    assert history.metadata[2].tick_size.as_tuple() == Decimal("0.0000100").as_tuple()
    assert history.effective_intervals[0][2] == T
    assert history.effective_intervals[2][2] is None
    assert repository.load_metadata("EURUSD").metadata == rows[-1]

    engine = MarketDataEngine(MarketDataConfig(("EURUSD",), clock_skew_seconds=0, require_m5=False), clock=FixedClock(T + timedelta(minutes=5)))
    for item in history.metadata:
        engine.set_metadata(item)
    replay_ticks = (
        tick(T - timedelta(minutes=1), sequence=1, bid=Decimal("1.1000"), ask=Decimal("1.1002")),
        tick(T, sequence=2),
        tick(T + timedelta(minutes=1), sequence=3),
        tick(T + timedelta(minutes=2), sequence=4),
    )
    for item in replay_ticks:
        assert engine.ingest_replay_tick(item, item.source_timestamp)[0]
        assert engine.validated_metadata_versions["EURUSD"][id(item)] in {"v1", "v2", "v3"}
    assert [engine.validated_metadata_versions["EURUSD"][id(item)] for item in replay_ticks] == ["v1", "v2", "v2", "v3"]
    conn.close()


def test_md24_corrupted_history_fails_atomically_and_conflicts_are_rejected(tmp_path):
    db_path = tmp_path / "corrupt.db"
    conn = sqlite3.connect(str(db_path))
    repository = MarketDataRepository(conn)
    first = metadata(version="v1", effective=T - timedelta(minutes=1), broker="EURUSD.a")
    second = metadata(version="v2", effective=T, broker="EURUSD.a")
    repository.save_metadata(first)
    repository.save_metadata(second)
    conn.commit()
    conn.execute("UPDATE market_symbol_metadata_versions SET payload='{' WHERE version='v2'")
    conn.commit()
    history = repository.load_metadata_versions("EURUSD.a")
    assert not history.ok and history.versions == ()
    assert history.failure.startswith("CORRUPTED_METADATA_HISTORY:v2:")
    with pytest.raises(ValueError, match="METADATA_EFFECTIVE_TIME_CONFLICT"):
        repository.save_metadata(metadata(version="v3", effective=first.effective_timestamp))
    conn.close()


def test_md24_versioned_migration_adds_broker_index_to_existing_history(tmp_path):
    db_path = tmp_path / "old-schema.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE market_symbol_metadata_versions (canonical_symbol TEXT NOT NULL, version TEXT NOT NULL, schema_version INTEGER NOT NULL, effective_ts TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(canonical_symbol,version))")
    row = metadata(version="old", effective=T, broker="EURUSD.a")
    from app.market_data import serialize_symbol_metadata
    from app.market_data.validation import canonical_timestamp
    conn.execute("INSERT INTO market_symbol_metadata_versions VALUES(?,?,?,?,?)", (
        row.canonical_symbol, row.version, 1, canonical_timestamp(row.effective_timestamp), serialize_symbol_metadata(row),
    ))
    repository = MarketDataRepository(conn)
    columns = {item[1] for item in conn.execute("PRAGMA table_info(market_symbol_metadata_versions)")}
    assert "broker_symbol" in columns
    assert conn.execute("SELECT version FROM market_data_schema_version WHERE component='market_data_repository'").fetchone()[0] == 2
    assert repository.load_metadata_versions("EURUSD.a").versions == (row,)
    conn.close()


@pytest.mark.parametrize("symbols", ["EURUSD", b"EURUSD", bytearray(b"EURUSD"), (), [], ("",), ("EURUSD", "EURUSD"), (" EURUSD",)])
def test_md25_replay_rejects_invalid_symbol_filter_before_processing(symbols):
    with pytest.raises(ValueError):
        HistoricalReplay((tick(T),), start=T, end=T, symbols=symbols)


def test_md25_replay_uses_exact_symbol_membership_and_inclusive_utc_boundaries():
    records = (tick(T, symbol="EUR"), tick(T, symbol="EURUSD", sequence=2), tick(T + timedelta(seconds=1), symbol="EURUSD", sequence=3))
    replay = HistoricalReplay(records, start=T, end=T + timedelta(seconds=1), symbols=["EURUSD"])
    assert replay.symbols == ("EURUSD",)
    assert replay.ticks == records[1:]
    assert HistoricalReplay(records, start=T, end=T).ticks == records[:2]
    with pytest.raises(ValueError, match="symbols must be a collection"):
        HistoricalReplay(records, start=T, end=T + timedelta(seconds=1), symbols="EURUSD")


@pytest.mark.parametrize("start,end", [
    (datetime(2026, 2, 2, 12, 0), T),
    (T, datetime(2026, 2, 2, 12, 1)),
    (T + timedelta(seconds=1), T),
])
def test_md25_replay_rejects_naive_or_reversed_times_before_filtering(start, end):
    with pytest.raises(ValueError):
        HistoricalReplay((tick(T),), start=start, end=end)


def test_md26_tick_size_precision_uses_numeric_significance_without_rounding():
    accepted = ("0.0100", "0.010", "0.01", "0.2500")
    for value in accepted:
        item = metadata(tick_size=Decimal(value), digits=2)
        assert item.tick_size == Decimal(value)
        assert item.tick_size.as_tuple() == Decimal(value).as_tuple()
    for value in ("0.0101", "0.2501"):
        with pytest.raises(ValueError, match="tick size exceeds digits precision"):
            metadata(tick_size=Decimal(value), digits=2)
    for value in (Decimal("0"), Decimal("-0.01"), Decimal("NaN"), Decimal("Infinity")):
        with pytest.raises(ValueError):
            metadata(tick_size=value, digits=2)
    with pytest.raises(ValueError):
        metadata(tick_size=0.01, digits=2)
