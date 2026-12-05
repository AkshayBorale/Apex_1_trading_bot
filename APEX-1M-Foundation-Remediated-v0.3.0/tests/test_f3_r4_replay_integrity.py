"""F3-R4 adversarial regression suite: replay integrity (horizon, failure, clock).

Each test asserts an actual state invariant, not merely that an exception is
raised.  A bypass attempt is rejected AND the protected state is verified to
be unchanged.

These tests are the regression coverage for the F3-R4 remediation:

* HIGH-1: terminal failure state is immutable under ordinary operations.
* HIGH-2: no instance-dictionary (__dict__) replacement of protected state.
* MEDIUM-1: replay clock reference is immutable after construction.
* MEDIUM-2: every surviving mutation vector is detected (paired with the
  F3-R4 mutation gate).

Arbitrary in-process code execution (object.__setattr__, monkey-patching,
ctypes, subclass __dict__) is outside the supported threat model and is
documented as such; it is not asserted here as blocked.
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
from app.market_data.clock import ReplayClock
from app.market_data.engine import _ReplayHorizon

T = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)
ONE_SECOND = timedelta(seconds=1)
ONE_HOUR = timedelta(hours=1)
END = T + timedelta(seconds=5)


def make_tick(at, symbol="EURUSD", sequence=1, source="S"):
    return MarketTick(symbol, Decimal("1.1000"), Decimal("1.1002"), at, source, sequence)


def make_engine(*, clock=lambda: T, symbols=("EURUSD",)):
    engine = MarketDataEngine(MarketDataConfig(symbols, clock_skew_seconds=0), clock=clock)
    return engine


class StubEngine:
    """Injectable engine for deterministic failure-point coverage."""

    def __init__(self, *, fail_ingest_on=None, fail_candles_on=None, fail_rejection_on=None):
        self.calls = 0
        self.candle_calls = 0
        self.rejection_calls = 0
        self.fail_ingest_on = fail_ingest_on
        self.fail_candles_on = fail_candles_on
        self.fail_rejection_on = fail_rejection_on
        self.ingested = []
        self.rejections = []

    def ingest_replay_tick(self, tick, ts):
        self.calls += 1
        self.ingested.append(tick)
        if self.fail_ingest_on is not None and self.calls == self.fail_ingest_on:
            raise RuntimeError(f"engine failure on ingest call {self.calls}")
        return (True, "OK")

    def record_replay_rejection(self, symbol, reason, ts):
        self.rejection_calls += 1
        self.rejections.append((symbol, reason, ts))
        if self.fail_rejection_on is not None and self.rejection_calls == self.fail_rejection_on:
            raise RuntimeError(f"rejection recording failure on call {self.rejection_calls}")

    def complete_replay_candles(self, now):
        self.candle_calls += 1
        if self.fail_candles_on is not None and self.candle_calls == self.fail_candles_on:
            raise RuntimeError("candle completion failure")
        return None

    def _fingerprint(self, tick):
        return (tick.source, tick.symbol, tick.source_sequence)


def failed_replay():
    """A replay driven into its terminal failed state by an engine fault."""
    engine = StubEngine(fail_ingest_on=1)
    replay = HistoricalReplay((make_tick(T, sequence=1),), start=T, end=END)
    with pytest.raises(RuntimeError, match="engine failure on ingest call 1"):
        replay._process_one(engine)
    assert replay._failed is True
    return replay


# ---------------------------------------------------------------------------
# HIGH-1: terminal failure state is immutable
# ---------------------------------------------------------------------------

def test_high1_clear_failed_after_failure_rejected():
    replay = failed_replay()
    index = replay.index
    with pytest.raises(AttributeError, match="terminal failure state is immutable"):
        replay._failed = False
    # Invariant: the failure state cannot be cleared; the replay stays failed.
    assert replay._failed is True
    assert replay.index == index
    assert replay.progress["complete"] is False


def test_high1_delete_failed_rejected():
    replay = failed_replay()
    with pytest.raises(AttributeError, match="_failed is immutable"):
        del replay._failed
    assert replay._failed is True
    assert replay.progress["complete"] is False


def test_high1_set_failed_on_fresh_replay_rejected():
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    with pytest.raises(AttributeError, match="terminal failure state is immutable"):
        replay._failed = False
    assert getattr(replay, "_failed", False) is False


def test_high1_no_resume_after_terminal_failure():
    """Verify that the _process_one guard at lines 884-887 in engine.py is present.
    
    This test distinguishes between:
    - _process_one's guard: "replay is in terminal failed state; no further advancement permitted"
    - _set_clock_time's guard: "terminal failed state cannot advance the replay clock"
    
    The FAILED_GUARD mutation removes the _process_one guard, causing the error to come
    from _set_clock_time instead. This test verifies the error message to detect the mutation.
    """
    replay = failed_replay()
    engine = StubEngine()
    
    # _process_one should fail at its own guard with the specific error message
    with pytest.raises(RuntimeError, match="replay is in terminal failed state"):
        replay._process_one(engine)
    
    # step and advance should fail at their own guards (different error messages)
    with pytest.raises(RuntimeError, match="terminal failed state"):
        replay.step(engine)
    with pytest.raises(RuntimeError, match="terminal failed state"):
        replay.advance(engine, 60)
        
    assert replay.index == 0
    assert replay.progress["complete"] is False


def test_high1_no_duplicate_relabel_after_failed_tick():
    replay = failed_replay()
    # A failed tick is recorded honestly as a failure, never as a duplicate,
    # and its fingerprint is not marked seen so it cannot be relabelled later.
    assert any(not r[0] and r[1] == "ENGINE_EXCEPTION" for r in replay.results)
    assert not any(r[1] == "DUPLICATE_TICK" for r in replay.results)
    stream = ("S", "EURUSD")
    fp = engine_fp = (make_tick(T).source, make_tick(T).symbol, make_tick(T).source_sequence)
    assert fp not in replay._seen_full[stream]
    assert replay.index == 0


def test_high1_no_index_advancement_after_failure():
    replay = failed_replay()
    before = replay.index
    engine = StubEngine()
    with pytest.raises(RuntimeError, match="terminal failed state"):
        replay._process_one(engine)
    assert replay.index == before
    assert replay.progress["processed"] == before


def test_medium2_tick_before_start_rejected():
    # A tick preceding the authorized start is never ingested, even if the
    # replay clock is wound forward past it.
    replay = HistoricalReplay((make_tick(T - ONE_SECOND, sequence=1),), start=T, end=END)
    replay.records = ((0, make_tick(T - ONE_SECOND, sequence=1)),)
    replay.index = 0
    engine = StubEngine()
    with pytest.raises(ValueError, match="precedes authorized replay start"):
        replay._process_one(engine)
    assert replay.index == 0
    assert engine.ingested == []


def test_high1_engine_exception_after_partial_mutation():
    # First tick succeeds (partial state mutation), second tick's engine fault
    # must enter terminal state without advancing past the failing tick.
    engine = StubEngine(fail_ingest_on=2)
    replay = HistoricalReplay(
        (make_tick(T, sequence=1), make_tick(T + ONE_SECOND, sequence=2)),
        start=T,
        end=END,
    )
    first = replay._process_one(engine)
    assert first == (True, "OK")
    assert replay.index == 1
    assert engine.calls == 1
    with pytest.raises(RuntimeError, match="engine failure on ingest call 2"):
        replay._process_one(engine)
    assert replay.index == 1  # not advanced past the failing tick
    assert replay._failed is True
    assert any(not r[0] and r[1] == "ENGINE_EXCEPTION" for r in replay.results)
    with pytest.raises(RuntimeError, match="terminal failed state"):
        replay.advance(engine, 60)


def test_medium2_horizon_expansion_blocked():
    replay = HistoricalReplay((make_tick(T, sequence=1), make_tick(T + ONE_HOUR, sequence=2)),
                              start=T, end=END)
    # The out-of-window tick is filtered at construction; nothing beyond end is
    # ever ingested, and advancing far past the window caps at the end boundary.
    assert replay.ticks == (make_tick(T, sequence=1),)
    engine = make_engine()
    replay.advance(engine, 3600)
    assert replay.replay_time == END
    assert replay.replay_time <= replay.end_time
    assert all(T <= tick.source_timestamp <= END for tick in engine.accepted_ticks["EURUSD"])


# ---------------------------------------------------------------------------
# HIGH-2: __dict__ bypass cannot replace protected replay state
# ---------------------------------------------------------------------------

def test_high2_dict_mutation_blocked():
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    original = replay._horizon
    with pytest.raises(AttributeError):
        replay.__dict__["_horizon"] = _ReplayHorizon(T, T + ONE_HOUR)
    assert replay._horizon is original
    assert replay.end_time == END
    assert not hasattr(replay, "__dict__")


def test_high2_horizon_reassignment_blocked():
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    original = replay._horizon
    with pytest.raises(AttributeError, match="_horizon is immutable"):
        replay._horizon = _ReplayHorizon(T, T + ONE_HOUR)
    assert replay._horizon is original
    assert replay.start_time == T
    assert replay.end_time == END


def test_high2_horizon_deletion_blocked():
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    with pytest.raises(AttributeError, match="_horizon is immutable"):
        del replay._horizon
    assert replay._horizon.start_time == T
    assert replay._horizon.end_time == END


def test_high2_start_end_mutation_blocked():
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    for name in ("_start_time", "_end_time", "start_time", "end_time"):
        with pytest.raises(AttributeError, match="is immutable after replay construction"):
            setattr(replay, name, T + ONE_HOUR)
        with pytest.raises(AttributeError, match="is immutable after replay construction"):
            delattr(replay, name)
    assert replay._start_time == T
    assert replay._end_time == END
    assert replay.start_time == T
    assert replay.end_time == END


# ---------------------------------------------------------------------------
# MEDIUM-1: replay clock integrity
# ---------------------------------------------------------------------------

def test_medium1_clock_replacement_blocked():
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    original = replay.replay_clock
    with pytest.raises(AttributeError, match="replay_clock is immutable"):
        replay.replay_clock = ReplayClock(T + ONE_HOUR)
    assert replay.replay_clock is original


def test_medium1_clock_deletion_blocked():
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    with pytest.raises(AttributeError, match="replay_clock is immutable"):
        del replay.replay_clock
    assert replay.replay_clock is not None


def test_medium1_owned_clock_cannot_be_advanced_directly():
    replay = HistoricalReplay((make_tick(T, sequence=1),), start=T, end=END)
    now = replay.replay_clock.now()
    with pytest.raises(AttributeError, match="owned replay clock"):
        replay.replay_clock.set(now + ONE_SECOND)
    with pytest.raises(AttributeError, match="owned replay clock"):
        replay.replay_clock._now = now + ONE_SECOND
    assert replay.replay_clock.now() == now
    assert replay.replay_time == now


def test_medium1_owned_clock_advances_only_through_replay_owner():
    replay = HistoricalReplay((make_tick(T, sequence=1),), start=T, end=END)
    target = T + ONE_SECOND
    assert replay._set_clock_time(target) == target
    assert replay.replay_clock.now() == target
    assert replay.replay_time == target


def test_medium1_standalone_clock_remains_mutable_and_monotonic():
    clock = ReplayClock(T)
    target = T + ONE_SECOND
    assert clock.set(target) == target
    with pytest.raises(ValueError, match="cannot move backwards"):
        clock.set(T)
    assert clock.now() == target


def test_medium1_replay_time_is_read_only_and_tracks_owned_clock():
    replay = HistoricalReplay((make_tick(T, sequence=1),), start=T, end=END)
    now = replay.replay_clock.now()
    with pytest.raises(AttributeError, match="replay_time is immutable"):
        replay.replay_time = now + ONE_SECOND
    assert replay.replay_time == replay.replay_clock.now() == now


def test_medium1_failed_replay_cannot_advance_owned_clock():
    replay = failed_replay()
    before = replay.replay_clock.now()
    with pytest.raises(RuntimeError, match="terminal failed state"):
        replay._set_clock_time(before + ONE_SECOND)
    assert replay.replay_clock.now() == before
    assert replay.replay_time == before


def test_medium1_progress_not_complete_after_final_candle_flush_failure():
    replay = HistoricalReplay((make_tick(T, sequence=1),), start=T, end=END)
    engine = StubEngine(fail_candles_on=2)
    with pytest.raises(RuntimeError, match="candle completion failure"):
        replay.advance(engine, elapsed_seconds=60)
    assert replay.index == len(replay.records)
    assert replay._failed is True
    assert replay.progress["complete"] is False
    assert replay.progress["failed"] is True
    assert replay.progress["failure_reason"] == "CANDLE_COMPLETION_EXCEPTION"


def test_medium1_clock_horizon_consistency_validated():
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    # Replay time can never be advanced beyond the authorized end boundary.
    replay.advance(make_engine(), 3600)
    assert replay.replay_time <= replay.end_time
    assert replay.replay_time == END


# ---------------------------------------------------------------------------
# Boundary / re-initialization / subclass hardening
# ---------------------------------------------------------------------------

def test_medium2_frozen_initialized_mutation_blocked():
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    with pytest.raises(AttributeError, match="is immutable after replay construction"):
        replay._frozen = False
    with pytest.raises(AttributeError, match="is immutable after replay construction"):
        replay._initialized = False
    assert replay._frozen is True
    assert replay._initialized is True


def test_medium2_reinitialization_blocked():
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    with pytest.raises(RuntimeError, match="initialized exactly once"):
        replay.__init__((make_tick(T + ONE_HOUR, sequence=9),), start=T, end=T + ONE_HOUR)
    assert replay.start_time == T
    assert replay.end_time == END
    assert replay.ticks == (make_tick(T),)


def test_medium2_late_tick_rejected():
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    replay.records = ((0, make_tick(T + ONE_HOUR, sequence=99)),)
    replay.index = 0
    engine = StubEngine()
    with pytest.raises(ValueError, match="exceeds authorized replay end"):
        replay._process_one(engine)
    assert replay.index == 0
    assert engine.ingested == []


def test_medium2_candle_completion_exception_terminal():
    engine = StubEngine(fail_candles_on=1)
    replay = HistoricalReplay((make_tick(T, sequence=1),), start=T, end=END)
    with pytest.raises(RuntimeError, match="candle completion failure"):
        replay._process_one(engine)
    assert replay.index == 0
    assert replay._failed is True
    assert any(r[1] == "CANDLE_COMPLETION_EXCEPTION" for r in replay.results)
    assert all(not r[0] for r in replay.results)


def test_medium2_result_recording_exception_terminal():
    tick = make_tick(T, sequence=1)
    engine = StubEngine()
    replay = HistoricalReplay((tick,), start=T, end=END)
    replay.results = _FailingList(fail_first=True)
    with pytest.raises(RuntimeError, match="result recording failure"):
        replay._process_one(engine)
    assert replay.index == 0
    assert replay._failed is True
    assert replay._failure_reason == "RESULT_RECORDING_EXCEPTION"  # REGRESSION: specialized terminal classification
    assert not replay._seen_full[(tick.source, tick.symbol)]
    assert replay.progress["complete"] is False
    assert replay.progress["failed"] is True
    assert len(replay.results) == 1
    assert not replay.results[0][0]


def test_medium2_subclass_cannot_widen_horizon():
    class SubReplay(HistoricalReplay):
        pass

    replay = SubReplay((make_tick(T),), start=T, end=END)
    for name in ("_end_time", "end_time", "_start_time", "start_time", "_horizon", "replay_clock"):
        with pytest.raises(AttributeError):
            setattr(replay, name, T + ONE_HOUR if "clock" not in name else ReplayClock(T + ONE_HOUR))
    assert replay.end_time == END
    assert replay.start_time == T
    assert all(T <= tick.source_timestamp <= END for tick in replay.ticks
               if isinstance(tick, MarketTick))


class _FailingList(list):
    """list that fails its first append to inject result-recording faults."""

    def __init__(self, fail_first=False):
        super().__init__()
        self.fail_first = fail_first

    def append(self, item):
        if self.fail_first:
            self.fail_first = False
            super().append(item)
            raise RuntimeError("result recording failure after partial mutation")
        super().append(item)
