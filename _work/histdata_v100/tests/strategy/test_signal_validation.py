"""Signal construction and independent validation."""
from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

import pytest

from app.strategy.config import DEFAULT_PROFILES, StrategyConfig
from app.strategy.engine import StrategyEngine
from app.strategy.enums import CandidateStatus, QualityGrade
from app.strategy.signals import build_signal, validate_signal
from tests.strategy.helpers import profile_for
from tests.strategy.support import metadata, trend_context

D = Decimal


def build(factory, factory_kwargs=None, symbol="XAUUSD", **overrides):
    chosen = profile_for(symbol, **overrides)
    ctx = factory(symbol=symbol, profile=chosen, **(factory_kwargs or {}))
    profiles = dict(DEFAULT_PROFILES)
    profiles[symbol] = chosen
    return ctx, chosen, StrategyEngine(StrategyConfig(profiles=profiles))


def selected_candidate():
    ctx, profile, engine = build(trend_context)
    (candidate,) = engine.evaluate_context(ctx).selected
    return ctx, profile, candidate


def test_selected_candidate_becomes_a_valid_signal():
    _, profile, candidate = selected_candidate()
    signal = build_signal(candidate)
    assert signal.signal_id.startswith("SIG_")
    assert signal.candidate_id == candidate.candidate_id
    assert signal.entry_reference == candidate.entry_reference
    assert validate_signal(signal, profile, metadata("XAUUSD")) == []


def test_signal_identity_is_deterministic():
    _, _, candidate = selected_candidate()
    assert build_signal(candidate).signal_id == build_signal(candidate).signal_id


def test_rejected_or_unselected_candidates_cannot_become_signals():
    ctx, _, engine = build(trend_context, {"pullback": False})
    result = engine.evaluate_context(ctx)
    assert not result.selected
    if result.candidates:
        with pytest.raises(ValueError):
            build_signal(result.candidates[0])


def test_c_grade_cannot_become_a_signal():
    _, _, candidate = selected_candidate()
    downgraded = replace(candidate, quality_grade=QualityGrade.C)
    with pytest.raises(ValueError):
        build_signal(downgraded)


def test_validator_catches_a_tampered_risk_distance():
    _, profile, candidate = selected_candidate()
    signal = build_signal(candidate)
    tampered = replace(signal, risk_distance=signal.risk_distance + D("0.01"))
    assert "RISK_DISTANCE_MISMATCH" in validate_signal(tampered, profile)


def test_validator_catches_metadata_version_mismatch():
    _, profile, candidate = selected_candidate()
    signal = build_signal(candidate)
    stale = metadata("XAUUSD", version="99")
    assert "METADATA_VERSION_MISMATCH" in validate_signal(signal, profile, stale)


def test_signal_model_rejects_inverted_geometry():
    _, _, candidate = selected_candidate()
    signal = build_signal(candidate)
    with pytest.raises(ValueError):
        replace(signal, stop_loss=signal.take_profit)


def test_no_trade_result_carries_no_signal():
    ctx, _, engine = build(trend_context, {"pullback": False})
    result = engine.evaluate_context(ctx)
    assert result.no_trade
    assert result.selected == ()
    assert result.no_trade_reasons


def test_signal_status_is_selected_and_not_executed():
    _, _, candidate = selected_candidate()
    signal = build_signal(candidate)
    assert signal.status is CandidateStatus.SELECTED
    assert candidate.status is CandidateStatus.SELECTED
