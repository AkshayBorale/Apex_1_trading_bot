"""F3-R1 adversarial regression tests: mandatory HistoricalReplay horizon enforcement.

Every test demonstrates that an invalid or missing replay boundary fails closed
*before* any unauthorized tick is processed by the engine.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.market_data import (
    HistoricalReplay,
    MarketDataConfig,
    MarketDataEngine,
    MarketTick,
)
from app.market_data.clock import require_utc
from app.strategy.engine import StrategyEngine
from app.strategy.replay import replay_market_data

T = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)
ONE_SECOND = timedelta(seconds=1)
ONE_HOUR = timedelta(hours=1)


def make_tick(at, symbol="EURUSD", sequence=1, source="CSV_LOCAL"):
    return MarketTick(symbol, Decimal("1.1000"), Decimal("1.1002"), at, source, sequence)


def make_engine(*, clock=lambda: T, symbols=("EURUSD",)):
    engine = MarketDataEngine(MarketDataConfig(symbols, clock_skew_seconds=0), clock=clock)
    return engine


# 1. Missing start cannot silently become None.
def test_f3_r1_missing_start_rejected_before_processing():
    with pytest.raises(TypeError):
        HistoricalReplay((make_tick(T),), end=T)


# 2. Missing end cannot silently become None.
def test_f3_r1_missing_end_rejected_before_processing():
    with pytest.raises(TypeError):
        HistoricalReplay((make_tick(T),), start=T)


# 3. Explicit null start/end are rejected.
def test_f3_r1_null_boundaries_rejected():
    with pytest.raises(ValueError):
        HistoricalReplay((make_tick(T),), start=None, end=T)
    with pytest.raises(ValueError):
        HistoricalReplay((make_tick(T),), start=T, end=None)


# 4. Non-datetime boundaries are rejected.
def test_f3_r1_non_datetime_boundaries_rejected():
    with pytest.raises(ValueError):
        HistoricalReplay((make_tick(T),), start="2026-03-01T12:00:00Z", end=T)
    with pytest.raises(ValueError):
        HistoricalReplay((make_tick(T),), start=T, end=42)


# 5. Naive timestamps are rejected.
def test_f3_r1_naive_timestamps_rejected():
    with pytest.raises(ValueError):
        HistoricalReplay((make_tick(T),), start=datetime(2026, 3, 1, 12, 0), end=T)
    with pytest.raises(ValueError):
        HistoricalReplay((make_tick(T),), start=T, end=datetime(2026, 3, 1, 12, 0))


# 6. Reversed boundaries are rejected before any tick is inspected.
def test_f3_r1_reversed_boundaries_rejected():
    with pytest.raises(ValueError, match="replay start must not exceed end"):
        HistoricalReplay((make_tick(T),), start=T + ONE_SECOND, end=T)


# 7. Empty replay dataset completes without processing any tick.
def test_f3_r1_empty_replay_dataset_complete_without_processing():
    replay = HistoricalReplay((), start=T, end=T + timedelta(minutes=1))
    assert replay.progress["complete"] is True
    assert replay.progress["processed"] == 0
    assert replay.ticks == ()
    engine = make_engine()
    assert replay.advance(engine, 60) == ()


# 8. A tick before start is filtered at construction and never reaches the engine.
def test_f3_r1_tick_before_start_not_processed():
    before = make_tick(T - ONE_HOUR, sequence=1)
    inside = make_tick(T, sequence=2)
    replay = HistoricalReplay((before, inside), start=T, end=T + ONE_SECOND)
    assert replay.ticks == (inside,)
    assert before not in replay.ticks
    engine = make_engine()
    assert replay.step(engine)[0] is True
    assert replay.progress["complete"] is True


# 9. A tick after end is filtered at construction and never reaches the engine.
def test_f3_r1_tick_after_end_not_processed():
    inside = make_tick(T, sequence=1)
    after = make_tick(T + ONE_HOUR, sequence=2)
    replay = HistoricalReplay((inside, after), start=T, end=T + ONE_SECOND)
    assert replay.ticks == (inside,)
    assert after not in replay.ticks
    engine = make_engine()
    assert replay.step(engine)[0] is True
    assert replay.progress["complete"] is True


# 10. Exact start equality is inclusive.
def test_f3_r1_exact_start_equality_inclusive():
    tick = make_tick(T, sequence=1)
    replay = HistoricalReplay((tick,), start=T, end=T)
    assert replay.ticks == (tick,)
    engine = make_engine()
    assert replay.step(engine)[0] is True


# 11. Exact end equality is inclusive.
def test_f3_r1_exact_end_equality_inclusive():
    tick = make_tick(T + ONE_SECOND, sequence=1)
    replay = HistoricalReplay((tick,), start=T, end=T + ONE_SECOND)
    assert replay.ticks == (tick,)
    engine = make_engine()
    assert replay.step(engine)[0] is True


# 12. A future-dated tick beyond the authorized end is excluded.
def test_f3_r1_future_dated_tick_beyond_end_excluded():
    future = make_tick(T + timedelta(days=1), sequence=1)
    replay = HistoricalReplay((future,), start=T, end=T + ONE_SECOND)
    assert replay.ticks == ()
    assert replay.progress["complete"] is True
    engine = make_engine()
    assert replay.advance(engine, 60) == ()


# 13. Out-of-order ticks: duplicate sequence detection is preserved.
def test_f3_r1_out_of_order_tick_detected():
    replay = HistoricalReplay(
        (make_tick(T + ONE_SECOND, sequence=2), make_tick(T, sequence=1)),
        start=T, end=T + ONE_SECOND,
    )
    engine = make_engine()
    assert replay.step(engine)[0] is True
    assert replay.step(engine) == (False, "OUT_OF_ORDER_SEQUENCE")
    assert replay.progress["complete"] is True


# 14. Duplicate sequence numbers are rejected.
def test_f3_r1_duplicate_sequence_rejected():
    replay = HistoricalReplay(
        (make_tick(T, sequence=1), make_tick(T + ONE_SECOND, sequence=1)),
        start=T, end=T + ONE_SECOND,
    )
    engine = make_engine()
    assert replay.step(engine)[0] is True
    result = replay.step(engine)
    assert result[1] == "DUPLICATE_SEQUENCE"
    assert replay.progress["complete"] is True


# 15. Multiple symbols sharing a replay are filtered by the authorized symbol set.
def test_f3_r1_multiple_symbols_sharing_replay():
    eur = make_tick(T, symbol="EURUSD", sequence=1)
    gbp = make_tick(T, symbol="GBPUSD", sequence=1)
    replay = HistoricalReplay(
        (eur, gbp), start=T, end=T + ONE_SECOND, symbols=("EURUSD", "GBPUSD")
    )
    assert replay.symbols == ("EURUSD", "GBPUSD")
    assert replay.ticks == (eur, gbp)
    eur_only = HistoricalReplay((eur, gbp), start=T, end=T + ONE_SECOND, symbols=("EURUSD",))
    assert eur_only.symbols == ("EURUSD",)
    assert eur_only.ticks == (eur,)


# 16. Direct HistoricalReplay.step invocation processes one record at a time.
def test_f3_r1_direct_step_invocation_processes_one_record():
    replay = HistoricalReplay(
        (make_tick(T, sequence=1), make_tick(T + ONE_SECOND, sequence=2)),
        start=T, end=T + ONE_SECOND,
    )
    engine = make_engine()
    assert replay.step(engine)[0] is True
    assert replay.progress["processed"] == 1
    assert replay.step(engine)[0] is True
    assert replay.progress["complete"] is True
    assert replay.step(engine) is None


# 17. Direct replay_market_data invocation drives a bounded replay to completion
#     and never accepts a tick outside the authorized horizon.
def test_f3_r1_replay_market_data_respects_horizon():
    in_horizon = make_tick(T, sequence=1)
    out_of_horizon = make_tick(T + ONE_HOUR, sequence=2)
    replay = HistoricalReplay((in_horizon, out_of_horizon), start=T, end=T + ONE_SECOND)
    engine = make_engine()
    results = replay_market_data(engine, replay, StrategyEngine(), symbols=("EURUSD",), step_seconds=1)
    assert isinstance(results, tuple)
    accepted = list(engine.accepted_ticks["EURUSD"])
    assert len(accepted) == 1
    assert accepted[0].source_timestamp == T


# 18. Post-construction horizon mutation is rejected: horizons are immutable.
def test_f3_r1_post_construction_horizon_mutation_rejected():
    replay = HistoricalReplay((make_tick(T),), start=T, end=T + ONE_SECOND)
    with pytest.raises(AttributeError):
        replay.start_time = T + timedelta(days=1)
    with pytest.raises(AttributeError):
        replay.end_time = T + timedelta(days=1)
    assert replay.start_time == T
    assert replay.end_time == T + ONE_SECOND


# 19. Invalid replay objects are rejected before any tick advances.
def test_f3_r1_invalid_replay_objects_rejected():
    engine = make_engine()
    with pytest.raises(ValueError, match="replay must be a HistoricalReplay instance"):
        replay_market_data(engine, "not-a-replay", None, step_seconds=1)

    class BrokenReplay(HistoricalReplay):
        @property
        def end_time(self):  # noqa: D401
            return None

    broken = BrokenReplay((make_tick(T),), start=T, end=T)
    with pytest.raises(ValueError, match="replay must define explicit start and end boundaries"):
        replay_market_data(engine, broken, None, step_seconds=1)


# 20. Repeated initialization of the same replay is deterministic.
def test_f3_r1_repeated_initialization_deterministic():
    rows = (make_tick(T, sequence=1), make_tick(T + ONE_SECOND, sequence=2))
    first = HistoricalReplay(rows, start=T, end=T + ONE_SECOND)
    second = HistoricalReplay(rows, start=T, end=T + ONE_SECOND)
    assert first.ticks == second.ticks
    assert first.start_time == second.start_time
    assert first.end_time == second.end_time
    first_engine, second_engine = make_engine(), make_engine()
    assert first.advance(first_engine, 60) == second.advance(second_engine, 60)


# 21. Completion cannot exceed the authorized end: advance is capped at end.
def test_f3_r1_completion_beyond_end_capped():
    replay = HistoricalReplay((make_tick(T, sequence=1),), start=T, end=T + ONE_SECOND)
    engine = make_engine()
    outcomes = replay.advance(engine, 3600)
    assert replay.progress["complete"] is True
    assert replay.replay_time == T + ONE_SECOND
    assert all(require_utc(tick.source_timestamp) <= T + ONE_SECOND for tick in engine.accepted_ticks["EURUSD"])


# 22. Alternate replay entry points (step, advance, replay_market_data) cannot
#     bypass the horizon contract: an out-of-horizon tick is never processed.
def test_f3_r1_no_alternate_entry_point_bypasses_horizon():
    after = make_tick(T + ONE_HOUR, sequence=1)
    replay = HistoricalReplay((after,), start=T, end=T + ONE_SECOND)
    assert replay.ticks == ()
    assert replay.progress["complete"] is True
    engine = make_engine()
    assert replay.step(engine) is None
    assert replay.advance(engine, 3600) == ()
    # replay_market_data validates the instance before advancing.
    with pytest.raises(ValueError):
        replay_market_data(engine, 42, None, step_seconds=1)
