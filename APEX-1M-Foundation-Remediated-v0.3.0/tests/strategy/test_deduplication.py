"""Duplicate and conflicting-signal protection."""
from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

from app.strategy.config import DEFAULT_PROFILES, StrategyConfig
from app.strategy.engine import StrategyEngine
from app.strategy.enums import CandidateStatus, Direction, RejectionReason, StrategyType
from app.strategy.opportunity.deduplicator import Deduplicator
from tests.strategy.helpers import profile_for
from tests.strategy.support import breakout_context, trend_context

D = Decimal


def build(factory, factory_kwargs=None, symbol="XAUUSD", **overrides):
    chosen = profile_for(symbol, **overrides)
    ctx = factory(symbol=symbol, profile=chosen, **(factory_kwargs or {}))
    profiles = dict(DEFAULT_PROFILES)
    profiles[symbol] = chosen
    return ctx, StrategyEngine(StrategyConfig(profiles=profiles))


def selected(factory=None, kwargs=None, **overrides):
    ctx, engine = build(factory or trend_context, kwargs, **overrides)
    (candidate,) = engine.evaluate_context(ctx).selected
    return candidate


def test_identical_candidates_are_collapsed():
    candidate = selected()
    result = Deduplicator().resolve([candidate, candidate])
    assert len(result.kept) == 1
    assert len(result.duplicates) == 1
    assert result.duplicates[0].rejection_reasons == (RejectionReason.DUPLICATE_SIGNAL,)


def test_same_geometry_from_two_strategies_is_a_duplicate():
    candidate = selected()
    other = replace(candidate, strategy=StrategyType.MOMENTUM_CONTINUATION)
    result = Deduplicator().resolve([candidate, other])
    assert len(result.kept) == 1 and len(result.duplicates) == 1


def test_opposite_directions_on_the_same_candle_conflict():
    candidate = selected()
    opposite = replace(candidate, direction=Direction.SELL, strategy=StrategyType.BREAKOUT,
                       stop_loss=candidate.entry_reference + D("1"),
                       take_profit=candidate.entry_reference - D("3"))
    result = Deduplicator().resolve([candidate, opposite])
    assert len(result.kept) == 1
    assert len(result.conflicts) == 1
    assert result.conflicts[0].rejection_reasons == (RejectionReason.CONFLICTING_SIGNAL,)


def test_different_confirmation_candles_are_independent():
    candidate = selected()
    later = replace(candidate, confirmation_candle_start=candidate.confirmation_candle_start
                    + timedelta(minutes=1), entry_reference=candidate.entry_reference + D("0.5"),
                    stop_loss=candidate.stop_loss + D("0.5"),
                    take_profit=candidate.take_profit + D("0.5"))
    result = Deduplicator().resolve([candidate, later])
    assert len(result.kept) == 2


def test_stateful_dedupe_makes_replay_idempotent():
    ctx, engine = build(breakout_context, {"trigger": True})
    first = engine.evaluate_context(ctx)
    second = engine.evaluate_context(ctx)
    assert first.selected and not second.selected
    assert any(item.status is CandidateStatus.REJECTED for item in second.rejected)


def test_reset_clears_history():
    candidate = selected()
    dedupe = Deduplicator()
    dedupe.resolve([candidate])
    dedupe.reset()
    result = dedupe.resolve([candidate])
    assert len(result.kept) == 1


def test_a_different_symbol_is_never_deduplicated_against_another():
    candidate = selected()
    other = replace(candidate, symbol="BTCUSD")
    result = Deduplicator().resolve([candidate, other])
    assert len(result.kept) == 2
