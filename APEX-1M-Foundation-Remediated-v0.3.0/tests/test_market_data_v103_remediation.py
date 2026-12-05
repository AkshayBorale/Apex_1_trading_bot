"""MD-11..MD-20 and public-pipeline integration regressions."""
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.db import ApexDB, init_db
from app.market_data import (
    CandleStatus, DataQuality, HistoricalReplay, MarketCandle, MarketDataConfig,
    MarketDataEngine, MarketMode, MarketSnapshot, MarketTick, QualityState,
    SymbolMetadata, SyntheticMarketDataProvider, SystemClock, deserialize_symbol_metadata,
    serialize_symbol_metadata, validate_candle_interval,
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


def meta(symbol="EURUSD", *, version="1", effective=T - timedelta(days=1), tick_size=Decimal("0.00001"), broker_symbol=None):
    return SymbolMetadata(
        broker_symbol or symbol, symbol, "EUR", "USD", "EUR", Decimal("100000"),
        tick_size, Decimal("1.25"), 5, Decimal("0.01"), Decimal("100"),
        Decimal("0.01"), "FOREX", "FULL", "SPEC_FEED", effective,
        "JPY", version,
    )


def tick(at, *, symbol="EURUSD", source="CSV_LOCAL", sequence=None, bid="1.10000", ask="1.10002", metadata_version=None):
    return MarketTick(symbol, Decimal(bid), Decimal(ask), at, source, sequence, metadata_version=metadata_version)


def engine(*, clock=None, symbols=("EURUSD",), require_m5=False, **config_overrides):
    config = MarketDataConfig(
        symbols, require_m5=require_m5, tick_stale_seconds=300, candle_stale_seconds=600,
        gap_seconds=120, spread_warning_ticks=Decimal("10"), spread_reject_ticks=Decimal("100"),
        **config_overrides,
    )
    value = MarketDataEngine(config, clock=clock or FixedClock(T))
    return value


def complete_m1(at=T, *, symbol="EURUSD", source="CSV_LOCAL", price=Decimal("1.10000")):
    return MarketCandle(symbol, "M1", price, price, price, price, at, at + timedelta(minutes=1), source, CandleStatus.COMPLETE)


def test_md11_live_time_methods_have_no_caller_time_and_replay_is_explicit():
    clock = FixedClock(T + timedelta(days=1))
    value = engine(clock=clock)
    value.set_metadata(meta())
    value.ingest_tick(tick(T, sequence=1))
    assert value.quality_live("EURUSD").state == QualityState.STALE
    assert value.quality_at_replay_time("EURUSD", T).state == QualityState.INCOMPLETE
    assert value.snapshot_at_replay_time("EURUSD", T).mode == MarketMode.REPLAY
    assert value.complete_live_candles() == clock.value
    with pytest.raises(TypeError):
        value.snapshot_live("EURUSD", T + timedelta(days=100))
    with pytest.raises(TypeError):
        value.quality_live("EURUSD", T - timedelta(days=100))
    with pytest.raises(TypeError):
        value.complete_live_candles(T + timedelta(days=100))
    production_default = MarketDataEngine(MarketDataConfig(("EURUSD",)), clock=SystemClock())
    with pytest.raises(ValueError, match="caller time is not accepted"):
        production_default.quality("EURUSD", T - timedelta(days=100))
    with pytest.raises(ValueError, match="caller time is not accepted"):
        production_default.snapshot("EURUSD", T - timedelta(days=100))
    with pytest.raises(ValueError, match="caller time is not accepted"):
        production_default.complete_candles(T + timedelta(days=100))


def test_md11_snapshot_reads_live_clock_once_and_uses_same_evaluation_time():
    clock = FixedClock(T + timedelta(minutes=2))
    value = engine(clock=clock)
    value.set_metadata(meta())
    value.ingest_tick(tick(T, sequence=1))
    value.complete_replay_candles(T + timedelta(minutes=1))
    clock.calls = 0
    snapshot = value.snapshot_live("EURUSD")
    assert clock.calls == 1
    assert snapshot.snapshot_timestamp == T + timedelta(minutes=2)
    assert snapshot.quality.state == QualityState.HEALTHY


def test_md11_replay_completion_uses_virtual_clock_and_never_live_clock():
    clock = FixedClock(T - timedelta(days=500))
    value = engine(clock=clock)
    value.set_metadata(meta())
    value.ingest_replay_tick(tick(T, sequence=1), T)
    assert value.complete_replay_candles(T + timedelta(seconds=59)) == T + timedelta(seconds=59)
    assert not isinstance(value.m1["EURUSD"][T], MarketCandle)
    value.complete_replay_candles(T + timedelta(minutes=1))
    assert isinstance(value.m1["EURUSD"][T], MarketCandle)
    assert clock.calls == 0


def test_shared_clock_contract_and_replay_candle_ingestion_are_explicit():
    clock = FixedClock(T - timedelta(days=300))
    value = engine(clock=clock)
    value.set_metadata(meta())
    candle = complete_m1(T)
    assert value.ingest_replay_candle(candle, T + timedelta(minutes=1))[0]
    snapshot = value.snapshot_at_replay_time("EURUSD", T + timedelta(minutes=1))
    assert snapshot.m1 == candle and snapshot.mode == MarketMode.REPLAY
    assert clock.calls == 0
    replay_clock = value.clock
    assert replay_clock.now() == T - timedelta(days=300)


def test_md11_stale_tick_m1_and_m5_are_independently_reported():
    now = T + timedelta(hours=1)
    value = engine(clock=FixedClock(now), require_m5=True)
    value.set_metadata(meta())
    value.ingest_tick(tick(T, sequence=1))
    for minute in range(5):
        start = T + timedelta(minutes=minute)
        value.ingest_candle_live(MarketCandle("EURUSD", "M1", Decimal("1.1"), Decimal("1.1"), Decimal("1.1"), Decimal("1.1"), start, start + timedelta(minutes=1), "CSV_LOCAL", CandleStatus.COMPLETE))
    value.ingest_candle_live(MarketCandle("EURUSD", "M5", Decimal("1.1"), Decimal("1.1"), Decimal("1.1"), Decimal("1.1"), T, T + timedelta(minutes=5), "CSV_LOCAL", CandleStatus.COMPLETE))
    quality = value.quality_live("EURUSD")
    assert {"STALE_TICK", "STALE_M1", "STALE_M5"} <= set(quality.reasons)
    assert quality.state == QualityState.STALE


def test_md12_csv_tick_future_skew_history_row_numbers_symbols_and_naive_time(tmp_path):
    path = tmp_path / "ticks.csv"
    path.write_text(
        "timestamp,symbol,bid,ask,sequence\n"
        f"{(T + timedelta(seconds=3)).isoformat()},EURUSD,1.10000,1.10002,1\n"
        f"{(T + timedelta(seconds=2)).isoformat()},EURUSD,1.10000,1.10002,2\n"
        f"{(T - timedelta(days=1)).isoformat()},USDJPY,150.000,150.002,1\n"
        "2026-02-02T12:00:00,EURUSD,1.10000,1.10002,3\n",
        encoding="utf-8",
    )
    provider = CSVMarketDataProvider(path, "tick", clock=FixedClock(T), clock_skew_seconds=2, symbols=("EURUSD",)).load()
    assert len(provider.ticks()) == 1
    assert provider.rejected == [(2, "FUTURE_TIMESTAMP"), (4, "SYMBOL_NOT_ENABLED"), (5, "timezone required")]
    multi = tmp_path / "multi.csv"
    multi.write_text(
        "timestamp,symbol,bid,ask,sequence\n"
        f"{T.isoformat()},EURUSD,1.10000,1.10002,1\n"
        f"{T.isoformat()},USDJPY,150.000,150.002,1\n",
        encoding="utf-8",
    )
    multi_provider = CSVMarketDataProvider(multi, "tick", clock=FixedClock(T), symbols=("EURUSD", "USDJPY")).load()
    assert [record.symbol for record in multi_provider.ticks()] == ["EURUSD", "USDJPY"]


def test_md12_csv_tick_replay_clock_allows_historical_virtual_source_time(tmp_path):
    future = T + timedelta(days=30)
    path = tmp_path / "replay.csv"
    path.write_text(f"timestamp,symbol,bid,ask,sequence\n{future.isoformat()},EURUSD,1.10000,1.10002,1\n", encoding="utf-8")
    provider = CSVMarketDataProvider(path, "tick", clock=FixedClock(T), clock_skew_seconds=0).load(replay_clock=future)
    assert len(provider.ticks()) == 1 and not provider.rejected


def test_csv_duplicate_sequence_and_unusable_synthetic_invalid_market_are_rejected(tmp_path):
    path = tmp_path / "sequence.csv"
    path.write_text(
        "timestamp,symbol,bid,ask,sequence\n"
        f"{T.isoformat()},EURUSD,1.10000,1.10002,7\n"
        f"{(T + timedelta(seconds=1)).isoformat()},EURUSD,1.10001,1.10003,7\n",
        encoding="utf-8",
    )
    provider = CSVMarketDataProvider(path, "tick", clock=FixedClock(T + timedelta(seconds=1))).load()
    assert len(provider.ticks()) == 1 and provider.rejected == [(3, "DUPLICATE_TICK")]
    with pytest.raises(ValueError, match="INVALID_BID_ASK"):
        SyntheticMarketDataProvider(3, "invalid_bid_ask", start=T, count=2).ticks()


def test_md12_csv_tick_pipeline_to_quality_and_snapshot(tmp_path):
    path = tmp_path / "pipeline.csv"
    path.write_text(
        "timestamp,symbol,bid,ask,sequence\n"
        f"{T.isoformat()},EURUSD,1.10000,1.10002,1\n"
        f"{(T + timedelta(seconds=1)).isoformat()},EURUSD,1.10001,1.10003,2\n",
        encoding="utf-8",
    )
    clock = FixedClock(T + timedelta(minutes=1))
    value = engine(clock=clock)
    value.set_metadata(meta())
    provider = CSVMarketDataProvider(path, "tick", clock=value.clock, symbols=value.config.symbols).load()
    for record in provider.ticks():
        assert value.ingest_tick(record)[0]
    for row, reason in provider.rejected:
        value.record_rejection("EURUSD", reason)
    value.complete_live_candles()
    snapshot = value.snapshot_live("EURUSD")
    assert snapshot.tick.source == "CSV_LOCAL"
    assert snapshot.m1 is not None and snapshot.quality.state == QualityState.HEALTHY
    assert snapshot.strategy_eligible


def test_md13_candle_alignment_single_validator_direct_and_csv(tmp_path):
    assert validate_candle_interval(T, T + timedelta(minutes=1), "M1").valid
    assert validate_candle_interval(T.replace(second=1), T.replace(second=1) + timedelta(minutes=1), "M1").code == "MISALIGNED_CANDLE_START"
    assert validate_candle_interval(T.replace(microsecond=1), T.replace(microsecond=1) + timedelta(minutes=1), "M1").code == "MISALIGNED_CANDLE_START"
    m5 = T.replace(minute=10)
    assert validate_candle_interval(m5, m5 + timedelta(minutes=5), "M5").valid
    assert validate_candle_interval(T.replace(minute=11), T.replace(minute=11) + timedelta(minutes=5), "M5").code == "MISALIGNED_CANDLE_START"
    assert validate_candle_interval(T, T + timedelta(minutes=2), "M1").code == "INVALID_CANDLE_INTERVAL"
    # Local 13:00+01:00 is the same aligned UTC instant as 12:00Z.
    offset_start = T.astimezone(timezone(timedelta(hours=1)))
    assert validate_candle_interval(offset_start, offset_start + timedelta(minutes=1), "M1").valid
    with pytest.raises(ValueError, match="MISALIGNED_CANDLE_START"):
        MarketCandle("EURUSD", "M1", Decimal("1"), Decimal("1"), Decimal("1"), Decimal("1"), T.replace(second=1), T.replace(second=1) + timedelta(minutes=1), "CSV_LOCAL", CandleStatus.COMPLETE)
    path = tmp_path / "bad-candle.csv"
    path.write_text("symbol,timeframe,open,high,low,close,start_time,end_time\nEURUSD,M1,1,1,.9,1,2026-02-02T12:00:01Z,2026-02-02T12:01:01Z\n", encoding="utf-8")
    provider = CSVMarketDataProvider(path, "candle", clock=FixedClock(T + timedelta(days=1))).load()
    assert provider.rejected == [(2, "MISALIGNED_CANDLE_START")]


def test_candle_incomplete_to_complete_transition_is_explicit():
    value = engine(clock=FixedClock(T + timedelta(minutes=1)))
    value.set_metadata(meta())
    incomplete = MarketCandle("EURUSD", "M1", Decimal("1.1"), Decimal("1.1"), Decimal("1.1"), Decimal("1.1"), T, T + timedelta(minutes=1), "CSV_LOCAL", CandleStatus.INCOMPLETE)
    complete = MarketCandle("EURUSD", "M1", Decimal("1.1"), Decimal("1.1"), Decimal("1.1"), Decimal("1.1"), T, T + timedelta(minutes=1), "CSV_LOCAL", CandleStatus.COMPLETE)
    assert value.ingest_candle_live(incomplete)[0]
    assert value.snapshot_live("EURUSD").m1 is None
    assert value.ingest_candle_live(complete)[0]
    assert value.snapshot_live("EURUSD").m1 == complete


def test_md14_snapshot_identity_provenance_and_health_contract():
    value = engine(clock=FixedClock(T + timedelta(minutes=1)))
    value.set_metadata(meta())
    value.ingest_tick(tick(T, sequence=1))
    value.ingest_candle_live(complete_m1(T))
    snapshot = value.snapshot_at_replay_time("EURUSD", T + timedelta(minutes=1))
    assert snapshot.strategy_eligible and snapshot.source_provenance == ("CSV_LOCAL", "SPEC_FEED")
    assert snapshot.tick_timestamp == T and snapshot.metadata_version == "1"
    q = DataQuality("EURUSD", QualityState.INCOMPLETE, ("MISSING_M1",))
    with pytest.raises(ValueError, match="SNAPSHOT_TICK_SYMBOL_MISMATCH"):
        MarketSnapshot("EURUSD", tick(T, symbol="USDJPY"), None, None, meta(), q, "CSV_LOCAL", T, T)
    with pytest.raises(ValueError, match="SNAPSHOT_M1_SYMBOL_MISMATCH"):
        MarketSnapshot("EURUSD", None, complete_m1(T, symbol="USDJPY"), None, meta(), q, "NONE", T, None)
    with pytest.raises(ValueError, match="SNAPSHOT_M5_SYMBOL_MISMATCH"):
        MarketSnapshot("EURUSD", None, None, MarketCandle("USDJPY", "M5", Decimal("1"), Decimal("1"), Decimal("1"), Decimal("1"), T, T + timedelta(minutes=5), "CSV_LOCAL", CandleStatus.COMPLETE), meta(), q, "NONE", T, None)
    with pytest.raises(ValueError, match="SNAPSHOT_METADATA_SYMBOL_MISMATCH"):
        MarketSnapshot("EURUSD", None, None, None, meta("USDJPY"), q, "NONE", T, None)
    with pytest.raises(ValueError, match="SNAPSHOT_QUALITY_SYMBOL_MISMATCH"):
        MarketSnapshot("EURUSD", None, None, None, None, DataQuality("USDJPY", QualityState.INCOMPLETE, ("MISSING_TICK",)), "NONE", T, None)
    with pytest.raises(ValueError, match="HEALTHY_SNAPSHOT_MISSING_REQUIRED_COMPONENT"):
        MarketSnapshot("EURUSD", None, None, None, meta(), DataQuality("EURUSD", QualityState.HEALTHY), "NONE", T, None)
    with pytest.raises(ValueError, match="SNAPSHOT_PROVENANCE_MISMATCH"):
        MarketSnapshot(snapshot.symbol, snapshot.tick, snapshot.m1, snapshot.m5, snapshot.metadata,
                       snapshot.quality, snapshot.source, snapshot.snapshot_timestamp,
                       snapshot.last_successful_update, spread=snapshot.spread,
                       source_provenance=("CSV_LOCAL",), metadata_version=snapshot.metadata_version,
                       observation_metadata_version=snapshot.observation_metadata_version)
    with pytest.raises(ValueError, match="SNAPSHOT_TICK_AFTER_EVALUATION"):
        MarketSnapshot("EURUSD", tick(T + timedelta(seconds=1)), None, None, None, q, "CSV_LOCAL", T, None)
    mixed = MarketSnapshot("EURUSD", snapshot.tick, complete_m1(T, source="SYNTHETIC_FIXTURE"), None,
                           snapshot.metadata, DataQuality("EURUSD", QualityState.STALE, ("MISSING_M5", "STALE_TICK")),
                           "CSV_LOCAL", T + timedelta(minutes=1), T, source_provenance=("CSV_LOCAL", "SYNTHETIC_FIXTURE", "SPEC_FEED"),
                           metadata_version="1", observation_metadata_version="1", require_m5=True)
    assert set(mixed.source_provenance) == {"CSV_LOCAL", "SYNTHETIC_FIXTURE", "SPEC_FEED"}
    mutable_reasons = ["MISSING_TICK"]
    immutable_quality = DataQuality("EURUSD", QualityState.INCOMPLETE, mutable_reasons)
    mutable_reasons.append("SPREAD_REJECTED")
    assert immutable_quality.reasons == ("MISSING_TICK",)


def test_md14_aggregated_candles_keep_all_contributing_sources():
    value = engine(clock=FixedClock(T + timedelta(minutes=6)), require_m5=True)
    value.set_metadata(meta())
    for minute in range(5):
        start = T + timedelta(minutes=minute)
        value.ingest_tick(tick(start + timedelta(seconds=10), source="CSV_LOCAL", sequence=minute))
        value.ingest_tick(tick(start + timedelta(seconds=20), source="SYNTHETIC_FIXTURE", sequence=minute))
    value.complete_live_candles()
    assert value.m1["EURUSD"][T].source == "MIXED"
    assert value.m1["EURUSD"][T].source_provenance == ("CSV_LOCAL", "SYNTHETIC_FIXTURE")
    assert value.m5["EURUSD"][T].source == "MIXED"
    assert value.m5["EURUSD"][T].source_provenance == ("CSV_LOCAL", "SYNTHETIC_FIXTURE")


def test_md15_metadata_serialization_exact_round_trip_and_versions(tmp_path):
    precise = meta(version="2", effective=T, tick_size=Decimal("0.00001"), broker_symbol="EURUSD.a")
    payload = serialize_symbol_metadata(precise)
    assert '"tick_size":"0.00001"' in payload
    assert deserialize_symbol_metadata(payload) == precise
    db = str(tmp_path / "metadata.db")
    init_db(db)
    with ApexDB(db) as conn:
        repo = MarketDataRepository(conn)
        repo.save_metadata(meta(version="1"))
        repo.save_metadata(precise)
    with ApexDB(db) as conn:
        repo = MarketDataRepository(conn)
        assert repo.load_metadata("EURUSD.a", version="2").metadata == precise
        assert repo.load_metadata("EURUSD", version="1").metadata == meta(version="1")
        assert repo.load_metadata("EURUSD").metadata == precise
        assert conn.execute("select count(*) from market_symbol_metadata_versions").fetchone()[0] == 2
        value = engine(clock=FixedClock(T + timedelta(minutes=1)))
        value.set_metadata(repo.load_metadata("EURUSD.a", version="2").metadata)
        value.ingest_tick(tick(T, sequence=1))
        value.ingest_candle_live(complete_m1(T))
        assert value.snapshot_live("EURUSD").metadata.version == "2"


def test_md15_optional_fields_malformed_and_legacy_metadata_fail_closed(tmp_path):
    minimal = SymbolMetadata("X", "X", "A", "B", "B", None, Decimal("0.01"), None, 2,
                             Decimal("1"), Decimal("10"), Decimal("1"), "CFD", "FULL", "FIXTURE", T,
                             None, "legacy-test")
    assert deserialize_symbol_metadata(serialize_symbol_metadata(minimal)) == minimal
    with pytest.raises(ValueError, match="MALFORMED_METADATA_PAYLOAD"):
        deserialize_symbol_metadata("{")
    incomplete = json.loads(serialize_symbol_metadata(minimal))
    del incomplete["tick_size"]
    with pytest.raises(ValueError, match="MISSING_METADATA_FIELDS"):
        deserialize_symbol_metadata(incomplete)
    db = str(tmp_path / "legacy.db")
    with ApexDB(db) as conn:
        repo = MarketDataRepository(conn)
        conn.execute("insert into market_symbol_metadata values(?,?,?,?)", ("EURUSD", "old", T.isoformat(), '{"broker_symbol":"EURUSD","source":"CSV"}'))
        result = repo.load_metadata("EURUSD")
        assert not result.ok and result.legacy and result.failure == "LEGACY_INCOMPLETE_METADATA"
        conn.execute("update market_symbol_metadata set payload=? where canonical_symbol=?", ("not-json", "EURUSD"))
        assert repo.load_metadata("EURUSD").failure == "MALFORMED_LEGACY_METADATA"


def test_md15_repository_obeys_caller_transaction_rollback(tmp_path):
    db = str(tmp_path / "rollback.db")
    init_db(db)
    with pytest.raises(RuntimeError):
        with ApexDB(db) as conn:
            MarketDataRepository(conn).save_metadata(meta())
            raise RuntimeError("rollback the caller transaction")
    with ApexDB(db) as conn:
        repo = MarketDataRepository(conn)
        assert repo.load_metadata("EURUSD").failure == "METADATA_NOT_FOUND"


def test_md16_replay_speed_progress_pause_stop_and_repeat_are_deterministic():
    rows = (tick(T, sequence=1), tick(T + timedelta(seconds=2), sequence=2), tick(T + timedelta(seconds=6), sequence=3))
    at_1x = HistoricalReplay(rows, start=T, end=T + timedelta(seconds=6), speed=1)
    one = engine()
    assert len(at_1x.advance(one, 1)) == 1
    assert at_1x.progress["virtual_time"] == T + timedelta(seconds=1)
    at_2x = HistoricalReplay(rows, start=T, end=T + timedelta(seconds=6), speed=2)
    two = engine()
    assert len(at_2x.advance(two, 1)) == 2
    assert at_2x.progress["virtual_time"] == T + timedelta(seconds=2)
    at_2x.pause()
    assert at_2x.advance(two, 10) == ()
    at_2x.resume()
    assert len(at_2x.advance(two, 2)) == 1 and at_2x.progress["complete"]
    at_2x.stop()
    assert at_2x.advance(two, 2) == ()
    repeated = HistoricalReplay(rows, start=T, end=T + timedelta(seconds=6), speed=2)
    repeated_engine = engine()
    assert repeated.advance(repeated_engine, 10) == HistoricalReplay(rows, start=T, end=T + timedelta(seconds=6), speed=2).advance(engine(), 10)
    empty = HistoricalReplay((), start=T, end=T, speed=Decimal("0.5"))
    assert empty.progress["complete"] and empty.advance(engine(), 1) == ()


def test_md16_replay_lifecycle_completes_candles_and_emits_strategy_snapshot():
    rows = tuple(tick(T + timedelta(minutes=i), sequence=i) for i in range(6))
    value = engine(require_m5=True)
    value.set_metadata(meta())
    replay = HistoricalReplay(rows, start=T, end=T + timedelta(minutes=5), speed=2)
    replay.start()
    processed = replay.advance(value, 150)
    assert len(processed) == 6 and replay.progress["complete"]
    snapshot = value.snapshot_at_replay_time("EURUSD", replay.progress["virtual_time"])
    assert snapshot.mode == MarketMode.REPLAY and snapshot.m1 is not None and snapshot.m5 is not None
    assert snapshot.quality.state == QualityState.HEALTHY and snapshot.strategy_eligible


def test_md17_sequence_scope_regression_duplicates_equal_time_and_missing_sequence():
    value = engine(clock=FixedClock(T + timedelta(minutes=1)), symbols=("EURUSD", "USDJPY"))
    value.set_metadata(meta())
    value.set_metadata(meta("USDJPY", tick_size=Decimal("0.001")))
    assert value.ingest_tick(tick(T, sequence=10))[0]
    assert value.ingest_tick(tick(T, sequence=10))[1] == "DUPLICATE_TICK"
    assert value.ingest_tick(tick(T + timedelta(seconds=1), sequence=9))[1] == "OUT_OF_ORDER_SEQUENCE"
    assert value.ingest_tick(tick(T, sequence=11))[0]
    assert value.ingest_tick(tick(T + timedelta(seconds=2), source="OTHER_FEED", sequence=1))[0]
    assert value.ingest_tick(tick(T + timedelta(seconds=3), sequence=None))[0]
    assert value.ingest_tick(tick(T + timedelta(seconds=4), sequence=None))[0]
    assert value.ingest_tick(tick(T + timedelta(seconds=3), sequence=None))[1] == "DUPLICATE_TICK"
    assert value.ingest_tick(tick(T, symbol="USDJPY", source="CSV_LOCAL", sequence=1, bid="150.000", ask="150.002"))[0]


def test_md17_sequence_reset_requires_new_source_session_identity():
    value = engine()
    value.set_metadata(meta())
    assert value.ingest_tick(tick(T, source="FEED_SESSION_1", sequence=500))[0]
    assert value.ingest_tick(tick(T + timedelta(seconds=1), source="FEED_SESSION_1", sequence=1))[1] == "OUT_OF_ORDER_SEQUENCE"
    assert value.ingest_tick(tick(T + timedelta(seconds=1), source="FEED_SESSION_2", sequence=1))[0]


def test_md17_sequence_can_begin_after_initially_missing_sequence():
    value = engine(clock=FixedClock(T + timedelta(minutes=1)))
    value.set_metadata(meta())
    assert value.ingest_tick(tick(T, sequence=None))[0]
    assert value.ingest_tick(tick(T + timedelta(seconds=1), sequence=20))[0]
    assert value.ingest_tick(tick(T + timedelta(seconds=2), sequence=19))[1] == "OUT_OF_ORDER_SEQUENCE"


def test_md18_metadata_lifecycle_revalidates_ticks_candles_and_effective_time():
    value = engine(clock=FixedClock(T + timedelta(minutes=1)))
    assert value.ingest_tick(tick(T, sequence=1, bid="1.10001", ask="1.10003"))[0]
    assert value.ingest_candle_live(MarketCandle("EURUSD", "M1", Decimal("1.10001"), Decimal("1.10001"), Decimal("1.10001"), Decimal("1.10001"), T, T + timedelta(minutes=1), "CSV_LOCAL", CandleStatus.COMPLETE))[0]
    value.set_metadata(meta(tick_size=Decimal("0.0001")))
    assert value.quality_at_replay_time("EURUSD", T).state == QualityState.INVALID
    assert "PRICE_MISALIGNED" in value.quality_at_replay_time("EURUSD", T).reasons
    assert "CANDLE_PRICE_MISALIGNED" in value.quality_live("EURUSD").reasons

    staged = engine(clock=FixedClock(T))
    staged.set_metadata(meta(version="future", effective=T + timedelta(minutes=1)))
    staged.ingest_tick(tick(T, sequence=1))
    assert staged.snapshot_live("EURUSD").metadata is None
    assert staged.quality_live("EURUSD").state == QualityState.INVALID


def test_md18_replay_selects_effective_metadata_version_without_mutating_snapshots():
    value = engine()
    v1 = meta(version="1", effective=T - timedelta(minutes=1))
    v2 = meta(version="2", effective=T + timedelta(minutes=1), tick_size=Decimal("0.00001"))
    value.set_metadata(v1)
    value.set_metadata(v2)
    value.ingest_replay_tick(tick(T, sequence=1, metadata_version="1"), T)
    old_snapshot = value.snapshot_at_replay_time("EURUSD", T)
    value.ingest_replay_tick(tick(T + timedelta(minutes=2), sequence=2, metadata_version="2"), T + timedelta(minutes=2))
    new_snapshot = value.snapshot_at_replay_time("EURUSD", T + timedelta(minutes=2))
    assert old_snapshot.metadata_version == "1" and old_snapshot.tick.source_timestamp == T
    assert new_snapshot.metadata_version == "2" and new_snapshot.tick.metadata_version == "2"


@pytest.mark.parametrize("kwargs", [
    {"symbols": ()}, {"symbols": ("EURUSD", "EURUSD")}, {"symbols": ("",)},
    {"tick_stale_seconds": True}, {"clock_skew_seconds": -1}, {"retention_days": -1},
    {"spread_warning_ticks": 1.0}, {"spread_reject_ticks": Decimal("NaN")},
    {"spread_warning_ticks": Decimal("11"), "spread_reject_ticks": Decimal("10")},
])
def test_md19_invalid_configuration_is_rejected(kwargs):
    base = {"symbols": ("EURUSD",)}
    base.update(kwargs)
    with pytest.raises(ValueError):
        MarketDataConfig(**base)


def test_md19_configuration_defensively_copies_symbols_and_is_immutable():
    symbols = ["EURUSD"]
    config = MarketDataConfig(symbols)
    symbols.append("USDJPY")
    assert config.symbols == ("EURUSD",)
    with pytest.raises(Exception):
        config.symbols = ("USDJPY",)


def test_md20_strict_replay_preserves_input_order_and_explicit_normalization_reports_reorder():
    rows = (tick(T + timedelta(seconds=2), sequence=2), tick(T, sequence=1))
    strict = HistoricalReplay(rows, start=T, end=T + timedelta(seconds=2))
    value = engine()
    value.set_metadata(meta())
    assert strict.step(value)[0]
    assert strict.step(value) == (False, "OUT_OF_ORDER_SEQUENCE")
    assert strict.rejections[0]["position"] == 1
    normalized = HistoricalReplay(rows, start=T, end=T + timedelta(seconds=2), normalize_order=True)
    other = engine()
    other.set_metadata(meta())
    assert normalized.reordered_count == 2
    assert normalized.step(other)[0] and normalized.progress["reordered"] == 2


def test_md20_streams_isolate_order_and_synthetic_out_of_order_fixture_is_rejected():
    rows = (
        tick(T + timedelta(seconds=2), source="FEED_A", sequence=1),
        tick(T, source="FEED_B", sequence=1),
    )
    value = engine()
    value.set_metadata(meta())
    replay = HistoricalReplay(rows, start=T, end=T + timedelta(seconds=2))
    assert replay.step(value)[0] and replay.step(value)[0]
    synthetic = SyntheticMarketDataProvider(7, "out_of_order_ticks", start=T, count=3).ticks()
    synthetic_engine = engine(clock=FixedClock(T + timedelta(minutes=1)), symbols=("SYNTH",))
    synthetic_engine.set_metadata(meta("SYNTH", tick_size=Decimal("0.00001")))
    scenario = HistoricalReplay(synthetic, start=T, end=T + timedelta(seconds=1))
    while scenario.step(synthetic_engine) is not None:
        pass
    assert scenario.rejections[-1]["reason"] == "OUT_OF_ORDER_TICK"
    assert synthetic_engine.quality_at_replay_time("SYNTH", T + timedelta(seconds=2)).state == QualityState.INVALID


def test_future_xm_interface_remains_unimplemented_and_network_free():
    from app.market_data import FutureXMDemoProvider
    provider = FutureXMDemoProvider()
    with pytest.raises(NotImplementedError):
        provider.ticks()
    with pytest.raises(NotImplementedError):
        provider.candles()


def test_integration_csv_candle_to_validated_snapshot(tmp_path):
    path = tmp_path / "candles.csv"
    start, end = T - timedelta(minutes=1), T
    path.write_text(
        "symbol,timeframe,open,high,low,close,start_time,end_time,status\n"
        f"EURUSD,M1,1.10000,1.10000,1.10000,1.10000,{start.isoformat()},{end.isoformat()},COMPLETE\n",
        encoding="utf-8",
    )
    provider = CSVMarketDataProvider(path, "candle", clock=FixedClock(T), symbols=("EURUSD",)).load()
    value = engine(clock=FixedClock(T))
    value.set_metadata(meta())
    for candle in provider.candles():
        assert value.ingest_candle_live(candle)[0]
    snapshot = value.snapshot_live("EURUSD")
    assert snapshot.m1 == provider.candles()[0]
    assert snapshot.quality.state == QualityState.INCOMPLETE


def test_integration_synthetic_ticks_build_m1_m5_spread_quality_snapshot():
    now = T + timedelta(minutes=5)
    value = engine(clock=FixedClock(now), symbols=("SYNTH",), require_m5=True)
    value.set_metadata(meta("SYNTH", tick_size=Decimal("0.00001")))
    provider = SyntheticMarketDataProvider(17, "trending", symbol="SYNTH", start=T, count=300)
    for record in provider.ticks():
        assert value.ingest_tick(record)[0]
    value.complete_live_candles()
    snapshot = value.snapshot_live("SYNTH")
    assert snapshot.m1 is not None and snapshot.m5 is not None
    assert snapshot.spread.state == "SPREAD_WARNING"
    assert snapshot.quality.state == QualityState.HEALTHY


def test_integration_stale_data_and_bad_input_never_yield_strategy_eligible():
    value = engine(clock=FixedClock(T + timedelta(hours=1)))
    value.set_metadata(meta())
    value.ingest_tick(tick(T, sequence=1))
    for minute in range(-5, 0):
        value.ingest_candle_live(complete_m1(T + timedelta(minutes=minute)))
    before = value.snapshot_live("EURUSD")
    assert not before.strategy_eligible and before.quality.state == QualityState.STALE
    value.record_rejection("EURUSD", "FUTURE_TIMESTAMP")
    after = value.snapshot_live("EURUSD")
    assert not after.strategy_eligible and after.quality.state == QualityState.INVALID

