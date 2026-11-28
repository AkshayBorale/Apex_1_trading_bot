"""STRAT-07 / STRAT-10: event-level duplicate protection with bounded memory."""
from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

from app.strategy.config import DEFAULT_PROFILES, StrategyConfig
from app.strategy.engine import StrategyEngine
from app.strategy.enums import StrategyType
from app.strategy.opportunity.deduplicator import Deduplicator
from tests.strategy.support import breakout_context, retest_context

D = Decimal


def breakout_candidate():
    ctx = breakout_context("XAUUSD", trigger=True)
    engine = StrategyEngine(StrategyConfig(profiles=dict(DEFAULT_PROFILES)))
    return engine.evaluate_context(ctx).selected[0]


def retest_candidate():
    ctx = retest_context("XAUUSD", hold=True)
    engine = StrategyEngine(StrategyConfig(profiles=dict(DEFAULT_PROFILES)))
    return engine.evaluate_context(ctx).selected[0]


def shift(candidate, minutes, base):
    delta = D(minutes) / D("100")
    return replace(
        candidate,
        confirmation_candle_start=candidate.confirmation_candle_start + timedelta(minutes=minutes),
        evaluation_time=candidate.evaluation_time + timedelta(minutes=minutes),
        entry_reference=candidate.entry_reference + delta,
        stop_loss=candidate.stop_loss + delta,
        take_profit=candidate.take_profit + delta,
        breakout_event_id=None,
    )


# ── Event identity ────────────────────────────────────────────────────────
def test_continuation_candles_of_one_event_cannot_repeat_the_immediate_candidate():
    candidate = breakout_candidate()
    assert candidate.strategy is StrategyType.BREAKOUT
    assert candidate.breakout_event_id
    continuation = replace(
        candidate,
        confirmation_candle_start=candidate.confirmation_candle_start + timedelta(minutes=1),
        evaluation_time=candidate.evaluation_time + timedelta(minutes=1),
        entry_reference=candidate.entry_reference + D("0.10"),
        stop_loss=candidate.stop_loss + D("0.10"),
        take_profit=candidate.take_profit + D("0.10"),
    )
    assert continuation.breakout_event_id == candidate.breakout_event_id
    result = Deduplicator().resolve([candidate, continuation])
    assert len(result.kept) == 1
    assert len(result.duplicates) == 1


def test_event_identity_is_deterministic_across_engines():
    ctx = breakout_context("XAUUSD", trigger=True)
    first = StrategyEngine(StrategyConfig(profiles=dict(DEFAULT_PROFILES))).evaluate_context(ctx)
    second = StrategyEngine(StrategyConfig(profiles=dict(DEFAULT_PROFILES))).evaluate_context(ctx)
    assert first.selected[0].breakout_event_id == second.selected[0].breakout_event_id


def test_retest_remains_independently_eligible_for_the_same_event():
    immediate = breakout_candidate()
    retest = retest_candidate()
    retest = replace(retest, breakout_event_id=immediate.breakout_event_id)
    result = Deduplicator().resolve([immediate, retest])
    assert len(result.kept) == 2
    assert {item.strategy for item in result.kept} == {
        StrategyType.BREAKOUT, StrategyType.BREAKOUT_RETEST}


def test_multiple_retests_of_one_event_stay_independent():
    first = retest_candidate()
    second = shift(first, 1, 0)
    result = Deduplicator().resolve([first, second])
    assert len(result.kept) == 2


# ── Bounded retention ─────────────────────────────────────────────────────
def test_capacity_limit_evicts_oldest_and_forgets_it():
    candidate = replace(breakout_candidate(), breakout_event_id=None)
    dedupe = Deduplicator(max_entries=2)
    first = shift(candidate, 1, 0)
    second = shift(candidate, 2, 0)
    third = shift(candidate, 3, 0)
    assert len(dedupe.resolve([first]).kept) == 1
    assert len(dedupe.resolve([second]).kept) == 1
    assert len(dedupe.resolve([third]).kept) == 1
    stats = dedupe.statistics()
    assert stats["emitted"] == 2 and stats["geometry"] == 2
    assert len(dedupe.resolve([first]).kept) == 1, "the evicted identity may be re-emitted"


def test_retention_expiry_frees_a_candle_identity():
    candidate = replace(breakout_candidate(), breakout_event_id=None)
    dedupe = Deduplicator(retention_minutes=60)
    first = candidate
    later = replace(first, evaluation_time=first.evaluation_time + timedelta(minutes=120))
    assert len(dedupe.resolve([first]).kept) == 1
    assert len(dedupe.resolve([later]).kept) == 1


def test_breakout_event_identity_is_retained_for_its_lifecycle():
    candidate = breakout_candidate()
    dedupe = Deduplicator(retention_minutes=10_000, event_retention_minutes=60)
    assert len(dedupe.resolve([candidate]).kept) == 1
    soon = replace(
        candidate,
        confirmation_candle_start=candidate.confirmation_candle_start + timedelta(minutes=1),
        evaluation_time=candidate.evaluation_time + timedelta(minutes=30),
        entry_reference=candidate.entry_reference + D("0.10"),
        stop_loss=candidate.stop_loss + D("0.10"),
        take_profit=candidate.take_profit + D("0.10"),
    )
    result = dedupe.resolve([soon])
    assert not result.kept and result.duplicates
    expired = replace(
        candidate,
        confirmation_candle_start=candidate.confirmation_candle_start + timedelta(minutes=2),
        evaluation_time=candidate.evaluation_time + timedelta(minutes=120),
        entry_reference=candidate.entry_reference + D("0.20"),
        stop_loss=candidate.stop_loss + D("0.20"),
        take_profit=candidate.take_profit + D("0.20"),
    )
    assert len(dedupe.resolve([expired]).kept) == 1


def test_long_running_scan_keeps_memory_bounded():
    candidate = replace(breakout_candidate(), breakout_event_id=None)
    dedupe = Deduplicator(max_entries=100, max_events=100)
    batch = []
    for index in range(1, 501):
        batch.append(shift(candidate, index, 0))
        if len(batch) == 50:
            dedupe.resolve(batch)
            batch = []
    stats = dedupe.statistics()
    assert stats["emitted"] <= 100 and stats["geometry"] <= 100 and stats["events"] <= 100


def test_same_candle_reprocessing_is_still_idempotent():
    candidate = breakout_candidate()
    dedupe = Deduplicator()
    assert len(dedupe.resolve([candidate]).kept) == 1
    result = dedupe.resolve([candidate])
    assert not result.kept and result.duplicates


def test_reset_clears_bounded_state():
    candidate = breakout_candidate()
    dedupe = Deduplicator()
    dedupe.resolve([candidate])
    dedupe.reset()
    assert dedupe.statistics()["emitted"] == 0
    assert len(dedupe.resolve([candidate]).kept) == 1
