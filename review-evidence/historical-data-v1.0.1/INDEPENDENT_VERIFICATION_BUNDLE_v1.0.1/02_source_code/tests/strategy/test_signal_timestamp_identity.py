"""STRAT-05: exact snapshot-time equality, source quality and signal identity."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.strategy.config import DEFAULT_PROFILES, StrategyConfig
from app.strategy.engine import StrategyEngine
from app.strategy.signals import build_signal, validate_signal
from tests.strategy.helpers import profile_for
from tests.strategy.support import metadata, trend_context

D = Decimal


def fixture():
    chosen = profile_for("XAUUSD")
    ctx = trend_context(profile=chosen)
    profiles = dict(DEFAULT_PROFILES)
    profiles["XAUUSD"] = chosen
    engine = StrategyEngine(StrategyConfig(profiles=profiles))
    candidate = engine.evaluate_context(ctx).selected[0]
    return chosen, build_signal(candidate)


def test_valid_signal_has_exact_matching_utc_timestamps():
    profile, signal = fixture()
    assert signal.evaluation_time == signal.source_snapshot_timestamp
    assert signal.evaluation_time.utcoffset() == timedelta(0)
    assert validate_signal(signal, profile, metadata("XAUUSD")) == []


def test_earlier_evaluation_timestamp_is_rejected_by_the_model():
    _profile, signal = fixture()
    with pytest.raises(ValueError, match="evaluation_time must equal"):
        replace(signal, evaluation_time=signal.evaluation_time - timedelta(minutes=1))


def test_later_evaluation_timestamp_is_rejected_by_the_model():
    _profile, signal = fixture()
    with pytest.raises(ValueError, match="evaluation_time must equal"):
        replace(signal, evaluation_time=signal.evaluation_time + timedelta(minutes=1))


def test_naive_timestamp_is_rejected():
    _profile, signal = fixture()
    with pytest.raises(ValueError, match="timezone-aware"):
        replace(signal, evaluation_time=datetime(2026, 1, 6, 12, 0))


def test_non_utc_offset_is_reported_by_the_validator():
    profile, signal = fixture()
    offset = timezone(timedelta(hours=5))
    shifted = signal.evaluation_time.astimezone(offset)
    assert shifted == signal.evaluation_time  # same instant, wrong presentation
    tampered = replace(signal, evaluation_time=shifted)
    assert "EVALUATION_TIME_NOT_UTC" in validate_signal(tampered, profile)


def test_wrong_symbol_profile_is_reported():
    _profile, signal = fixture()
    assert "SYMBOL_PROFILE_MISMATCH" in validate_signal(signal, profile_for("BTCUSD"))


def test_missing_metadata_version_is_reported():
    profile, signal = fixture()
    tampered = replace(signal, metadata_version=None)
    assert "MISSING_METADATA_VERSION" in validate_signal(tampered, profile, metadata("XAUUSD"))


def test_source_quality_cannot_claim_health_without_an_eligible_snapshot():
    _profile, signal = fixture()
    with pytest.raises(ValueError, match="HEALTHY"):
        replace(signal, source_snapshot_quality="DEGRADED")


def test_missing_identity_is_reported():
    profile, signal = fixture()
    tampered = replace(signal, candidate_id="")
    assert "MISSING_IDENTITY" in validate_signal(tampered, profile)


def test_empty_configuration_version_is_rejected_by_the_model():
    _profile, signal = fixture()
    with pytest.raises(ValueError, match="config_version"):
        replace(signal, config_version="")


def test_invalid_price_geometry_is_rejected_by_the_model():
    _profile, signal = fixture()
    with pytest.raises(ValueError):
        replace(signal, stop_loss=signal.take_profit)


def test_existing_geometry_tampering_is_detected_by_the_validator():
    profile, signal = fixture()
    tampered = replace(signal, risk_distance=signal.risk_distance + D("0.01"))
    assert "RISK_DISTANCE_MISMATCH" in validate_signal(tampered, profile)
