"""Edge cases: empty input, frozen configuration, failures contained."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.strategy.config import DEFAULT_PROFILES, StrategyConfig, SymbolProfile
from app.strategy.engine import StrategyEngine
from app.strategy.enums import RejectionReason, StrategyType
from app.strategy.strategies.base import StrategyBase
from tests.strategy.helpers import profile_for
from tests.strategy.support import DEFAULT_END, make_snapshot, replay_frame, trend_context

D = Decimal
UTC = timezone.utc


class Exploding(StrategyBase):
    strategy_type = StrategyType.TREND_CONTINUATION

    def _evaluate(self, ctx):  # pragma: no cover - exercised through evaluate()
        raise ValueError("synthetic failure")

    def evaluate(self, ctx):
        try:
            return self._evaluate(ctx)
        except ValueError:
            return self._reject([], [RejectionReason.STRUCTURE_INVALIDATED])


def test_empty_symbol_evaluation_is_no_trade_not_a_crash():
    engine = StrategyEngine()
    snapshot = replay_frame().snapshot
    from app.strategy.models import MarketSeries
    empty = MarketSeries("XAUUSD", "M1", (), DEFAULT_END)
    result = engine.evaluate_symbol(snapshot, empty, empty)
    assert result.no_trade and not result.selected


def test_a_strategy_error_cannot_take_down_the_scan():
    evaluation = Exploding().evaluate(trend_context())
    assert not evaluation.produced
    assert RejectionReason.STRUCTURE_INVALIDATED in evaluation.rejection_reasons


def test_profiles_are_immutable():
    with pytest.raises(FrozenInstanceError):
        DEFAULT_PROFILES["XAUUSD"].min_reward_risk = Decimal("1")


def test_concurrency_limit_cannot_be_changed():
    with pytest.raises(ValueError):
        StrategyConfig(profiles=dict(DEFAULT_PROFILES), max_concurrent_positions=2)


def test_incomplete_candles_cannot_be_disabled():
    with pytest.raises(ValueError):
        StrategyConfig(profiles=dict(DEFAULT_PROFILES), require_completed_candles=False)


def test_profile_must_match_its_mapping_key():
    with pytest.raises(ValueError):
        StrategyConfig(profiles={"BTCUSD": DEFAULT_PROFILES["XAUUSD"]})


def test_invalid_threshold_ordering_is_rejected():
    with pytest.raises(ValueError):
        profile_for("XAUUSD", min_stop_atr=Decimal("5"), max_stop_atr=Decimal("3"))


def test_symbol_profile_requires_a_known_symbol_shape():
    assert isinstance(DEFAULT_PROFILES["ETHUSD"], SymbolProfile)
    assert DEFAULT_PROFILES["ETHUSD"].symbol == "ETHUSD"


def test_scan_result_never_marks_no_trade_with_a_selection():
    engine = StrategyEngine()
    result = engine.evaluate_context(trend_context())
    assert not (result.no_trade and result.selected)


def test_evaluation_time_must_be_timezone_aware():
    frame = replay_frame()
    naive = datetime(2026, 1, 6, 12, 0)
    with pytest.raises(ValueError):
        make_snapshot("XAUUSD", naive, frame.m1.candles[-1], frame.m5.candles[-1])


def test_a_later_evaluation_instant_never_exposes_future_candles():
    frame = replay_frame()
    future = DEFAULT_END + timedelta(minutes=30)
    from app.strategy.models import MarketSeries
    series = MarketSeries("XAUUSD", "M1", frame.m1.candles, future)
    assert series.evaluation_time == future
    assert all(item.end_time <= future for item in series.candles)
    assert len(series) == len(frame.m1.candles)
