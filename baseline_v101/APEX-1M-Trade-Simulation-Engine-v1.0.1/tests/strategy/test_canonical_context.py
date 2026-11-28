"""STRAT-02: caller-derived context values are never authoritative."""
from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

import pytest

from app.strategy.config import DEFAULT_PROFILES, StrategyConfig
from app.strategy.engine import StrategyEngine
from app.strategy.regime.regime_detector import unknown_regime
from tests.strategy.helpers import profile_for
from tests.strategy.support import metadata, trend_context

D = Decimal


def canonical_result(ctx=None):
    ctx = ctx or trend_context()
    return StrategyEngine(StrategyConfig(profiles=dict(DEFAULT_PROFILES))).evaluate_context(ctx)


def test_forged_indicators_are_recalculated():
    ctx = trend_context()
    forged_indicator = replace(ctx.m5_indicators, ema_fast=D("1"), vwap=D("1"), atr=D("1"))
    forged = replace(ctx, m5_indicators=forged_indicator, m1_indicators=forged_indicator)
    baseline = canonical_result(ctx).selected[0]
    result = StrategyEngine(StrategyConfig(profiles=dict(DEFAULT_PROFILES))).evaluate_context(forged)
    assert result.selected[0].candidate_id == baseline.candidate_id
    assert result.selected[0].quality_score == baseline.quality_score
    assert result.selected[0].stop_loss == baseline.stop_loss


def test_caller_supplied_weaker_profile_is_ignored():
    ctx = trend_context()
    weaker = replace(ctx.profile, min_reward_risk=D("99"))
    forged = replace(ctx, profile=weaker)
    result = StrategyEngine(StrategyConfig(profiles=dict(DEFAULT_PROFILES))).evaluate_context(forged)
    assert result.selected, "the authoritative configuration must decide, not the caller profile"


def test_configured_weak_profile_does_apply_authoritatively():
    weak = profile_for("XAUUSD", min_reward_risk=D("99"))
    profiles = dict(DEFAULT_PROFILES)
    profiles["XAUUSD"] = weak
    ctx = trend_context(profile=weak)
    result = StrategyEngine(StrategyConfig(profiles=profiles)).evaluate_context(ctx)
    assert not result.selected


def test_forged_regime_is_recalculated():
    ctx = trend_context()
    forged = replace(ctx, regime=unknown_regime("forged"))
    baseline = canonical_result(ctx)
    result = StrategyEngine(StrategyConfig(profiles=dict(DEFAULT_PROFILES))).evaluate_context(forged)
    assert result.regime.regime is baseline.regime.regime
    assert result.selected[0].candidate_id == baseline.selected[0].candidate_id


def test_forged_metadata_is_replaced_by_the_snapshot_metadata():
    ctx = trend_context()
    forged = replace(ctx, metadata=metadata("XAUUSD", version="99"))
    result = StrategyEngine(StrategyConfig(profiles=dict(DEFAULT_PROFILES))).evaluate_context(forged)
    assert result.selected[0].metadata_version == "1"


def test_inconsistent_m1_series_never_produces_a_candidate():
    ctx = trend_context()
    forged = replace(ctx, m1=replace(ctx.m1, candles=ctx.m1.candles[:-1]))
    result = StrategyEngine(StrategyConfig(profiles=dict(DEFAULT_PROFILES))).evaluate_context(forged)
    assert result.no_trade
    assert result.candidates == ()


def test_ineligible_snapshot_is_rejected_before_any_strategy():
    ctx = trend_context(degraded=True)
    result = StrategyEngine(StrategyConfig(profiles=dict(DEFAULT_PROFILES))).evaluate_context(ctx)
    assert result.no_trade
    assert not any(trace.strategy is not None for trace in result.traces)
    assert "DATA_NOT_ELIGIBLE" in result.notes


def test_unknown_symbol_is_rejected():
    ctx = trend_context()
    engine = StrategyEngine(StrategyConfig(profiles={"BTCUSD": DEFAULT_PROFILES["BTCUSD"]}))
    with pytest.raises(ValueError, match="profile"):
        engine.evaluate_context(ctx)


def test_valid_canonical_context_is_reconstructed_once():
    ctx = trend_context()
    engine = StrategyEngine(StrategyConfig(profiles=dict(DEFAULT_PROFILES)))
    canonical = engine.canonical_context(ctx)
    assert canonical.snapshot is ctx.snapshot
    assert canonical.m1 is ctx.m1 and canonical.m5 is ctx.m5
    assert canonical.profile == engine.config.profile("XAUUSD")
