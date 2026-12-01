"""F3-R3 adversarial regression suite: replay horizon immutability and fail-stop advancement.

Security properties asserted here, not merely exception types:

* The originally authorized [start, end] horizon is immutable under ordinary
  Python attribute operations: no assignment, deletion, configuration
  replacement, or constructor reinitialization can widen it after
  construction.  Arbitrary in-process code execution
  (object.__setattr__, monkey-patching, subclass overrides) is outside this
  protection boundary and is documented as such in engine.py.
* The effective end boundary never expands: no tick beyond it is ever
  ingested, and replay time never exceeds it.
* A failed tick is never silently dropped: engine, candle-completion, and
  result-recording failures enter a permanent terminal failed state with the
  original error preserved for diagnosis; no index/clock advancement and no
  duplicate result may follow.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import subprocess
import sys

import pytest

from app.market_data import (
    HistoricalReplay,
    MarketDataConfig,
    MarketDataEngine,
    MarketTick,
)
from app.market_data.clock import ReplayClock
from app.market_data.engine import _ReplayHorizon
from app.strategy.engine import StrategyEngine
from app.strategy.replay import replay_market_data

ROOT = Path(__file__).resolve().parents[1]
ENGINE_PATH = ROOT / "app" / "market_data" / "engine.py"

T = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)
ONE_SECOND = timedelta(seconds=1)
ONE_HOUR = timedelta(hours=1)
END = T + timedelta(seconds=5)


def make_tick(at, symbol="EURUSD", sequence=1, source="S"):
    return MarketTick(symbol, Decimal("1.1000"), Decimal("1.1002"), at, source, sequence)


def make_engine(*, clock=lambda: T, symbols=("EURUSD",)):
    engine = MarketDataEngine(MarketDataConfig(symbols, clock_skew_seconds=0), clock=clock)
    return engine


class RecordingList(list):
    """list that fails its first append, to inject result-recording faults."""

    def __init__(self, fail_first=False):
        super().__init__()
        self.fail_first = fail_first

    def append(self, item):
        if self.fail_first:
            self.fail_first = False
            raise RuntimeError("result recording failure")
        super().append(item)


class StubEngine:
    """Injectable engine for deterministic failure-point coverage."""

    def __init__(
        self,
        fail_ingest_on=None,
        fail_candles_on=None,
        fail_rejection_on=None,
    ):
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


# ---------------------------------------------------------------------------
# Horizon mutation (F3-R3-A)
# ---------------------------------------------------------------------------

def test_assign_frozen_false_is_blocked():
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    with pytest.raises(AttributeError, match="_frozen is immutable"):
        replay._frozen = False
    # The original horizon is still enforced: an out-of-horizon record is rejected.
    replay.records = ((0, make_tick(T + ONE_HOUR, sequence=9)),)
    replay.index = 0
    with pytest.raises(ValueError, match="exceeds authorized replay end"):
        replay._process_one(make_engine())
    assert replay.start_time == T
    assert replay.end_time == END


def test_assign_private_end_time_is_blocked():
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    with pytest.raises(AttributeError, match="_end_time is immutable"):
        replay._end_time = T + timedelta(days=1)
    assert replay._end_time == END
    assert replay.end_time == END


def test_assign_private_start_time_is_blocked():
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    with pytest.raises(AttributeError, match="_start_time is immutable"):
        replay._start_time = T - timedelta(days=1)
    assert replay._start_time == T


def test_assign_public_end_time_is_blocked():
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    with pytest.raises(AttributeError, match="end_time is immutable"):
        replay.end_time = T + timedelta(days=1)
    assert replay.end_time == END


def test_assign_public_start_time_is_blocked():
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    with pytest.raises(AttributeError, match="start_time is immutable"):
        replay.start_time = T - timedelta(days=1)
    assert replay.start_time == T


def test_delete_private_boundaries_is_blocked():
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    with pytest.raises(AttributeError, match="_end_time is immutable"):
        del replay._end_time
    with pytest.raises(AttributeError, match="_start_time is immutable"):
        del replay._start_time
    assert replay._end_time == END
    assert replay._start_time == T


def test_delete_public_boundaries_is_blocked():
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    with pytest.raises(AttributeError, match="end_time is immutable"):
        del replay.end_time
    with pytest.raises(AttributeError, match="start_time is immutable"):
        del replay.start_time
    assert replay.end_time == END
    assert replay.start_time == T


def test_replace_configuration_object_is_blocked():
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    original = replay._horizon
    with pytest.raises(AttributeError, match="_horizon is immutable"):
        replay._horizon = _ReplayHorizon(T, T + timedelta(days=1))
    assert replay._horizon is original
    assert replay.end_time == END


def test_constructor_reinitialization_is_blocked():
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    with pytest.raises(RuntimeError, match="initialized exactly once"):
        replay.__init__((make_tick(T + ONE_HOUR, sequence=9),), start=T, end=T + timedelta(hours=3))
    # Original horizon and records are intact after the rejected reinitialization.
    assert replay.start_time == T
    assert replay.end_time == END
    assert replay.ticks == (make_tick(T),)


def test_reversed_boundaries_rejected_before_any_tick_inspected():
    with pytest.raises(ValueError, match="replay start must not exceed end"):
        HistoricalReplay((make_tick(T),), start=T + ONE_HOUR, end=T)


# ---------------------------------------------------------------------------
# Runtime enforcement (F3-R3-B)
# ---------------------------------------------------------------------------

def test_out_of_horizon_tick_filtered_at_construction():
    inside = make_tick(T, sequence=1)
    outside = make_tick(T + ONE_HOUR, sequence=2)
    replay = HistoricalReplay((inside, outside), start=T, end=END)
    assert replay.ticks == (inside,)
    assert outside not in replay.ticks


def test_out_of_horizon_tick_rejected_at_processing_time():
    late = make_tick(T + ONE_HOUR, sequence=99)
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    replay.records = ((0, late),)  # tamper: inject a record outside the authorized horizon
    replay.index = 0
    engine = StubEngine()
    with pytest.raises(ValueError, match="exceeds authorized replay end"):
        replay._process_one(engine)
    # Fail closed: index not advanced, nothing ingested, no terminal state consumed.
    assert replay.index == 0
    assert engine.ingested == []
    assert replay.progress["complete"] is False
    # The boundary check raises before mutation, so a retry re-raises instead of accepting.
    with pytest.raises(ValueError, match="exceeds authorized replay end"):
        replay._process_one(engine)


def test_out_of_horizon_tick_rejected_at_ingestion():
    replay = HistoricalReplay((make_tick(T),), start=T, end=END)
    replay.records = ((0, make_tick(T + ONE_HOUR, sequence=7)),)
    replay.index = 0
    engine = StubEngine()
    with pytest.raises(ValueError):
        replay.step(engine)
    assert engine.ingested == []
    assert replay.index == 0


def test_replay_time_cannot_exceed_end_after_advance():
    replay = HistoricalReplay((make_tick(T, sequence=1),), start=T, end=END)
    engine = make_engine()
    replay.advance(engine, 3600)  # far beyond the 5-second window
    assert replay.replay_time == END
    assert replay.replay_time <= replay.end_time
    assert replay.progress["complete"] is True


def test_replay_clock_cannot_move_backwards():
    clock = ReplayClock(T)
    with pytest.raises(ValueError, match="cannot move backwards"):
        clock.set(T - ONE_SECOND)
    assert clock.now() == T


def test_replay_clock_is_monotonic_across_steps():
    replay = HistoricalReplay(
        (make_tick(T, sequence=1), make_tick(T + ONE_SECOND, sequence=2)),
        start=T,
        end=END,
    )
    engine = make_engine()
    replay._process_one(engine)
    first = replay.replay_time
    replay._process_one(engine)
    assert replay.replay_time >= first


def test_snapshot_timestamps_remain_within_authorized_horizon():
    replay = HistoricalReplay((make_tick(T, sequence=1),), start=T, end=END)
    engine = make_engine()
    replay.advance(engine, 3600)
    assert replay.replay_time <= replay.end_time
    snapshot = engine.snapshot_at_replay_time("EURUSD", replay.end_time)
    assert snapshot.snapshot_timestamp <= replay.end_time


def test_candle_completion_never_exceeds_end():
    replay = HistoricalReplay((make_tick(T, sequence=1),), start=T, end=END)
    engine = make_engine()
    replay.advance(engine, 3600)
    # Every accepted tick is within the authorized horizon; nothing beyond end is ingested.
    assert replay.replay_time <= replay.end_time
    assert all(T <= tick.source_timestamp <= END for tick in engine.accepted_ticks["EURUSD"])


def test_corrupted_replay_object_is_rejected_by_runner():
    engine = make_engine()
    with pytest.raises(ValueError, match="HistoricalReplay instance"):
        replay_market_data(engine, "not-a-replay", None, step_seconds=1)
    with pytest.raises(ValueError, match="HistoricalReplay instance"):
        replay_market_data(engine, 42, None, step_seconds=1)

    class BrokenReplay(HistoricalReplay):
        @property
        def end_time(self):  # noqa: D401
            return None

    broken = BrokenReplay((make_tick(T),), start=T, end=T)
    with pytest.raises(ValueError, match="explicit start and end boundaries"):
        replay_market_data(engine, broken, None, step_seconds=1)


# ---------------------------------------------------------------------------
# Exception safety (F3-R3-C)
# ---------------------------------------------------------------------------

def test_engine_raises_before_mutation_enters_terminal_state():
    engine = StubEngine(fail_ingest_on=1)
    replay = HistoricalReplay((make_tick(T, sequence=1),), start=T, end=END)
    with pytest.raises(RuntimeError, match="engine failure on ingest call 1"):
        replay._process_one(engine)
    assert replay.index == 0
    assert replay._failed is True
    assert any(r["reason"] == "ENGINE_EXCEPTION" for r in replay.rejections)
    assert any(r[1] == "ENGINE_EXCEPTION" for r in replay.results)
    # Permanent terminal failure: no retry, no silent advance.
    with pytest.raises(RuntimeError, match="terminal failed state"):
        replay._process_one(engine)
    with pytest.raises(RuntimeError, match="terminal failed state"):
        replay.step(engine)
    with pytest.raises(RuntimeError, match="terminal failed state"):
        replay.advance(engine, 60)
    assert replay.progress["complete"] is False


def test_engine_raises_after_partial_mutation_is_terminal():
    engine = StubEngine(fail_ingest_on=2)
    replay = HistoricalReplay(
        (make_tick(T, sequence=1), make_tick(T + ONE_SECOND, sequence=2)),
        start=T,
        end=END,
    )
    first = replay._process_one(engine)
    assert first == (True, "OK")
    assert replay.index == 1
    with pytest.raises(RuntimeError, match="engine failure on ingest call 2"):
        replay._process_one(engine)
    # The failing tick is not silently dropped or re-processed.
    assert replay.index == 1
    assert replay._failed is True
    assert engine.calls == 2  # exactly one ingestion attempt per tick
    with pytest.raises(RuntimeError, match="terminal failed state"):
        replay.advance(engine, 60)


def test_candle_completion_raises_enters_terminal_state():
    engine = StubEngine(fail_candles_on=1)
    replay = HistoricalReplay((make_tick(T, sequence=1),), start=T, end=END)
    with pytest.raises(RuntimeError, match="candle completion failure"):
        replay._process_one(engine)
    assert replay.index == 0
    assert replay._failed is True
    assert any(r["reason"] == "CANDLE_COMPLETION_EXCEPTION" for r in replay.rejections)
    assert any(r[1] == "CANDLE_COMPLETION_EXCEPTION" for r in replay.results)
    # Failure is recorded honestly, not as a successful tick.
    assert all(not r[0] for r in replay.results)
    with pytest.raises(RuntimeError, match="terminal failed state"):
        replay.step(engine)


def test_result_recording_failure_enters_terminal_state():
    engine = StubEngine()
    replay = HistoricalReplay((make_tick(T, sequence=1),), start=T, end=END)
    replay.results = RecordingList(fail_first=True)
    with pytest.raises(RuntimeError, match="result recording failure"):
        replay._process_one(engine)
    assert replay.index == 0
    assert replay._failed is True
    # Exactly one failure entry recorded; no duplicate result.
    assert len(replay.results) == 1
    assert not replay.results[0][0]
    with pytest.raises(RuntimeError, match="terminal failed state"):
        replay._process_one(engine)


def test_repeated_advancement_after_failure_fails_closed():
    engine = StubEngine(fail_ingest_on=1)
    replay = HistoricalReplay((make_tick(T, sequence=1),), start=T, end=END)
    with pytest.raises(RuntimeError):
        replay._process_one(engine)
    for _ in range(3):
        with pytest.raises(RuntimeError, match="terminal failed state"):
            replay.advance(engine, 60)
    assert replay.index == 0
    assert replay._failed is True


def test_no_duplicate_processing_on_failure():
    engine = StubEngine(fail_ingest_on=1)
    replay = HistoricalReplay((make_tick(T, sequence=1),), start=T, end=END)
    with pytest.raises(RuntimeError):
        replay._process_one(engine)
    assert engine.calls == 1
    assert len(engine.ingested) == 1


def test_no_duplicate_results_on_success():
    engine = make_engine()
    replay = HistoricalReplay(
        (make_tick(T, sequence=1), make_tick(T + ONE_SECOND, sequence=2)),
        start=T,
        end=END,
    )
    replay._process_one(engine)
    replay._process_one(engine)
    assert replay.index == 2
    assert len(replay.results) == 2
    assert replay.progress["processed"] == 2


def test_index_and_clock_consistency_after_success():
    engine = make_engine()
    replay = HistoricalReplay(
        (make_tick(T, sequence=1), make_tick(T + ONE_SECOND, sequence=2)),
        start=T,
        end=END,
    )
    replay._process_one(engine)
    assert replay.index == 1
    assert replay.replay_time == T
    replay._process_one(engine)
    assert replay.index == 2
    assert replay.replay_time == T + ONE_SECOND
    assert replay.replay_time <= replay.end_time
    assert replay.progress["complete"] is True


def test_terminal_failure_preserves_original_error():
    engine = StubEngine(fail_ingest_on=1)
    replay = HistoricalReplay((make_tick(T, sequence=1),), start=T, end=END)
    with pytest.raises(RuntimeError):
        replay._process_one(engine)
    assert any("engine failure on ingest call 1" in r["error"] for r in replay.rejections)
    assert replay._failed is True


def test_snapshot_generation_failure_propagates_without_corrupting_state():
    engine = make_engine()
    replay = HistoricalReplay((make_tick(T, sequence=1),), start=T, end=T + timedelta(minutes=2))
    original = engine.snapshot_at_replay_time

    def raising_snapshot(symbol, now):
        raise RuntimeError("snapshot generation failure")

    engine.snapshot_at_replay_time = raising_snapshot
    try:
        with pytest.raises(RuntimeError, match="snapshot generation failure"):
            replay_market_data(engine, replay, StrategyEngine(), symbols=("EURUSD",), step_seconds=60)
    finally:
        engine.snapshot_at_replay_time = original
    # The successfully processed tick is accounted for; nothing is silently lost or duplicated.
    assert replay.index == 1
    assert replay.progress["processed"] == 1


# ---------------------------------------------------------------------------
# CI (F3-R3-D)
# ---------------------------------------------------------------------------

def test_canonical_test_command_runs_from_project_root():
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "tests"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert completed.returncode == 0, completed.stderr


def test_full_test_discovery_collects_without_errors():
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", str(ROOT / "tests")],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert completed.returncode == 0, completed.stderr


def test_static_audit_invocation_passes():
    completed = subprocess.run(
        [sys.executable, "tools/static_audit.py"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "STATIC AUDIT: PASS" in completed.stdout


def test_dependency_installation_file_exists():
    requirements = ROOT / "requirements-ci.txt"
    assert requirements.is_file()
    content = requirements.read_text(encoding="utf-8")
    assert "pytest" in content
