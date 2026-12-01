"""F3-R2 adversarial regression tests: replay horizon integrity, failure safety,
and protected-file integrity.

These tests demonstrate meaningful security outcomes rather than merely checking
that exceptions occur.  Genuine project dataclasses and isolated fixtures are
used throughout.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

import pytest

from app.market_data import (
    HistoricalReplay,
    MarketDataConfig,
    MarketDataEngine,
    MarketTick,
)
from app.market_data.clock import ReplayClock
from app.strategy.replay import replay_market_data
from app.strategy.engine import StrategyEngine

ROOT = Path(__file__).resolve().parents[1]
ENGINE_PATH = ROOT / "app" / "market_data" / "engine.py"
REPLAY_PATH = ROOT / "app" / "strategy" / "replay.py"

T = datetime(2026, 5, 1, 12, 0, tzinfo=timezone.utc)


def make_tick(at, symbol="EURUSD", sequence=1, source="S"):
    return MarketTick(symbol, Decimal("1.1000"), Decimal("1.1002"), at, source, sequence)


def make_engine(*, clock=lambda: T, symbols=("EURUSD",)):
    engine = MarketDataEngine(MarketDataConfig(symbols, clock_skew_seconds=0), clock=clock)
    return engine


class StubEngine:
    """Minimal engine stub for failure-injection tests."""

    def __init__(self, fail_on_call=None):
        self.calls = 0
        self.fail_on_call = fail_on_call
        self.ingested = []
        self.rejections = []

    def ingest_replay_tick(self, tick, ts):
        self.calls += 1
        self.ingested.append(tick)
        if self.fail_on_call is not None and self.calls == self.fail_on_call:
            raise RuntimeError(f"engine failure on call {self.calls}")
        return (True, "OK")

    def record_replay_rejection(self, symbol, reason, ts):
        self.rejections.append((symbol, reason, ts))

    def complete_replay_candles(self, now):
        pass

    def _fingerprint(self, tick):
        return (tick.source, tick.symbol, tick.source_sequence)


# ---------------------------------------------------------------------------
# Horizon integrity (F3-R2-B)
# ---------------------------------------------------------------------------

def test_private_boundary_reassignment_blocked():
    replay = HistoricalReplay((make_tick(T),), start=T, end=T + timedelta(seconds=5))
    with pytest.raises(AttributeError, match="immutable after replay construction"):
        replay._end_time = T + timedelta(days=1)
    assert replay._end_time == T + timedelta(seconds=5)


def test_public_boundary_reassignment_blocked():
    replay = HistoricalReplay((make_tick(T),), start=T, end=T + timedelta(seconds=5))
    with pytest.raises(AttributeError, match="immutable after replay construction"):
        replay.start_time = T + timedelta(days=1)
    assert replay.start_time == T


def test_cannot_shrink_start_time():
    replay = HistoricalReplay((make_tick(T),), start=T, end=T + timedelta(seconds=5))
    with pytest.raises(AttributeError, match="immutable after replay construction"):
        replay._start_time = T - timedelta(days=1)
    assert replay._start_time == T


def test_replay_time_cannot_exceed_end_after_advance():
    replay = HistoricalReplay((make_tick(T),), start=T, end=T + timedelta(seconds=5))
    engine = make_engine()
    replay.advance(engine, 3600)  # far beyond the 5-second window
    assert replay.replay_time == T + timedelta(seconds=5)
    assert replay.replay_time <= replay.end_time


def test_replay_clock_cannot_move_backwards():
    clock = ReplayClock(T)
    with pytest.raises(ValueError, match="cannot move backwards"):
        clock.set(T - timedelta(seconds=1))
    assert clock.now() == T


def test_tick_beyond_end_is_rejected_at_processing_time():
    replay = HistoricalReplay((make_tick(T),), start=T, end=T + timedelta(seconds=5))
    # Records are pre-filtered at construction; a synthetic late tick rejected
    # if fed through _process_one directly.
    late = make_tick(T + timedelta(hours=1), sequence=99)
    replay.records = ((0, late),)  # force an out-of-horizon record into the stream
    replay.index = 0
    engine = make_engine()
    with pytest.raises(ValueError, match="exceeds authorized replay end"):
        replay._process_one(engine)
    # Fail closed: index not advanced past the rejected tick.
    assert replay.index == 0


def test_invalid_replay_state_fails_closed_on_advance():
    replay = HistoricalReplay((make_tick(T),), start=T, end=T + timedelta(seconds=5))
    engine = StubEngine(fail_on_call=1)
    with pytest.raises(RuntimeError, match="engine failure on call 1"):
        replay._process_one(engine)
    assert replay._failed is True
    # Subsequent advancement fails closed.
    with pytest.raises(RuntimeError, match="terminal failed state"):
        replay._process_one(engine)
    with pytest.raises(RuntimeError, match="terminal failed state"):
        replay.advance(engine, 60)


# ---------------------------------------------------------------------------
# Exception safety (F3-R2-C)
# ---------------------------------------------------------------------------

def test_engine_exception_before_state_mutation_no_silent_loss():
    engine = StubEngine(fail_on_call=1)
    replay = HistoricalReplay(
        (make_tick(T, sequence=1), make_tick(T + timedelta(seconds=1), sequence=2)),
        start=T,
        end=T + timedelta(seconds=10),
    )
    with pytest.raises(RuntimeError, match="engine failure on call 1"):
        replay._process_one(engine)
    # Index NOT advanced: the failed tick is explicitly failed, not silently dropped.
    assert replay.index == 0
    assert replay._failed is True
    assert any(r["reason"] == "ENGINE_EXCEPTION" for r in replay.rejections)
    assert any(r[1] == "ENGINE_EXCEPTION" for r in replay.results)


def test_engine_exception_after_partial_mutation():
    engine = StubEngine(fail_on_call=2)
    replay = HistoricalReplay(
        (make_tick(T, sequence=1), make_tick(T + timedelta(seconds=1), sequence=2)),
        start=T,
        end=T + timedelta(seconds=10),
    )
    first = replay._process_one(engine)
    assert first == (True, "OK")
    assert replay.index == 1
    with pytest.raises(RuntimeError, match="engine failure on call 2"):
        replay._process_one(engine)
    # The second tick is not silently dropped; the replay is terminal-failed.
    assert replay.index == 1  # not advanced past the failing tick
    assert replay._failed is True
    with pytest.raises(RuntimeError, match="terminal failed state"):
        replay._process_one(engine)


def test_repeated_advancement_after_failure_fails_closed():
    engine = StubEngine(fail_on_call=1)
    replay = HistoricalReplay((make_tick(T),), start=T, end=T + timedelta(seconds=10))
    with pytest.raises(RuntimeError):
        replay._process_one(engine)
    # Repeated advancement keeps failing closed; no resume/retry.
    for _ in range(3):
        with pytest.raises(RuntimeError, match="terminal failed state"):
            replay.advance(engine, 60)
    assert replay.index == 0


def test_index_and_clock_consistency_after_success():
    engine = make_engine()
    replay = HistoricalReplay(
        (make_tick(T, sequence=1), make_tick(T + timedelta(seconds=1), sequence=2)),
        start=T,
        end=T + timedelta(seconds=10),
    )
    assert replay._process_one(engine)[0] is True
    assert replay.index == 1
    assert replay.progress["processed"] == 1
    assert replay.replay_time >= T
    assert replay._process_one(engine)[0] is True
    assert replay.index == 2
    assert replay.progress["complete"] is True


def test_no_duplicate_processing_on_failure():
    engine = StubEngine(fail_on_call=1)
    replay = HistoricalReplay((make_tick(T, sequence=1),), start=T, end=T + timedelta(seconds=10))
    with pytest.raises(RuntimeError):
        replay._process_one(engine)
    # Exactly one ingestion attempt recorded; no duplicate.
    assert engine.calls == 1
    assert len(engine.ingested) == 1


# ---------------------------------------------------------------------------
# Integrity controls (F3-R2-A)
# ---------------------------------------------------------------------------

def _protected_hashes(module_path):
    """Return the PROTECTED_HASHES dict from a protected-file test module."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(module_path.stem, str(module_path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.PROTECTED_HASHES


def test_replay_driver_hash_covered_in_both_protected_files():
    safety = _protected_hashes(ROOT / "tests" / "strategy" / "test_safety_boundaries.py")
    simulation = _protected_hashes(ROOT / "tests" / "simulation" / "test_simulation_offline.py")
    expected = sha256(REPLAY_PATH.read_bytes()).hexdigest()
    assert safety["app/strategy/replay.py"] == expected
    assert simulation["app/strategy/replay.py"] == expected


def test_changed_replay_driver_is_detected():
    original = REPLAY_PATH.read_bytes()
    tampered = original.replace(b"HistoricalReplay", b"HistoricalReplaX", 1)
    assert sha256(tampered).hexdigest() != sha256(original).hexdigest()
    safety = _protected_hashes(ROOT / "tests" / "strategy" / "test_safety_boundaries.py")
    assert safety["app/strategy/replay.py"] == sha256(original).hexdigest()
    assert sha256(tampered).hexdigest() != safety["app/strategy/replay.py"]


def test_existing_engine_hash_protection_intact():
    safety = _protected_hashes(ROOT / "tests" / "strategy" / "test_safety_boundaries.py")
    simulation = _protected_hashes(ROOT / "tests" / "simulation" / "test_simulation_offline.py")
    expected = sha256(ENGINE_PATH.read_bytes()).hexdigest()
    assert safety["app/market_data/engine.py"] == expected
    assert simulation["app/market_data/engine.py"] == expected


def test_baseline_consistency_all_protected_files_match():
    for module in (
        ROOT / "tests" / "strategy" / "test_safety_boundaries.py",
        ROOT / "tests" / "simulation" / "test_simulation_offline.py",
    ):
        hashes = _protected_hashes(module)
        for rel, expected in hashes.items():
            actual = sha256((ROOT / rel).read_bytes()).hexdigest()
            assert actual == expected, f"{rel} digest mismatch"


# ---------------------------------------------------------------------------
# API misuse / trust boundary (F3-R2-D)
# ---------------------------------------------------------------------------

def test_invalid_replay_object_rejected_before_advance():
    engine = make_engine()
    with pytest.raises(ValueError, match="replay must be a HistoricalReplay instance"):
        replay_market_data(engine, "not-a-replay", None, step_seconds=1)
    with pytest.raises(ValueError, match="replay must be a HistoricalReplay instance"):
        replay_market_data(engine, 42, None, step_seconds=1)
    with pytest.raises(ValueError, match="replay must be a HistoricalReplay instance"):
        replay_market_data(engine, object(), None, step_seconds=1)


def test_replay_without_horizon_rejected_by_runner():
    engine = make_engine()

    class BrokenReplay(HistoricalReplay):
        @property
        def end_time(self):  # noqa: D401
            return None

    broken = BrokenReplay((make_tick(T),), start=T, end=T)
    with pytest.raises(ValueError, match="explicit start and end boundaries"):
        replay_market_data(engine, broken, None, step_seconds=1)


def test_subclass_cannot_expand_horizon_via_attributes():
    # Even a subclass cannot widen the authorized window through the public or
    # private attribute surface; the constructor freeze blocks reassignment.
    class SubReplay(HistoricalReplay):
        pass

    replay = SubReplay((make_tick(T),), start=T, end=T + timedelta(seconds=5))
    with pytest.raises(AttributeError):
        replay._end_time = T + timedelta(days=1)
    with pytest.raises(AttributeError):
        replay.end_time = T + timedelta(days=1)
    assert replay.end_time == T + timedelta(seconds=5)
    # Records remain filtered to the authorized window.
    assert all(
        T <= tick.source_timestamp <= T + timedelta(seconds=5)
        for tick in replay.ticks
        if isinstance(tick, MarketTick)
    )


def test_normal_construction_and_advance_still_safe():
    # Supported API usage remains safe and deterministic.
    engine = make_engine()
    replay = HistoricalReplay(
        (make_tick(T, sequence=1), make_tick(T + timedelta(seconds=1), sequence=2)),
        start=T,
        end=T + timedelta(seconds=10),
    )
    results = replay.advance(engine, 60)
    assert len(results) == 2
    assert replay.progress["complete"] is True
    assert replay.replay_time <= replay.end_time
