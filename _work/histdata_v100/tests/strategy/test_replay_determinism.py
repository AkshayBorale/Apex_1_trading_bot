"""Deterministic replay: stable identities, no clock, no look-ahead, idempotency."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest

from app.strategy.config import DEFAULT_PROFILES, StrategyConfig
from app.strategy.engine import StrategyEngine
from app.strategy.enums import RejectionReason
from app.strategy.models import MarketSeries
from app.strategy.replay import ReplayFrame, run_portfolio_replay, run_replay
from tests.strategy.support import DEFAULT_END, replay_frame

D = Decimal


def engine(symbol="XAUUSD"):
    return StrategyEngine(StrategyConfig(profiles=dict(DEFAULT_PROFILES)))


def test_identical_inputs_produce_identical_results():
    frame = replay_frame()
    first = run_replay(engine(), [frame])
    second = run_replay(engine(), [frame])
    assert first[0].selected[0].candidate_id == second[0].selected[0].candidate_id
    assert first[0].selected[0].quality_score == second[0].selected[0].quality_score
    assert first[0].selected[0].stop_loss == second[0].selected[0].stop_loss
    assert first[0].no_trade == second[0].no_trade


def test_replay_uses_the_supplied_time_not_the_system_clock():
    frame = replay_frame()
    result = run_replay(engine(), [frame])[0]
    assert result.evaluation_time == frame.snapshot.snapshot_timestamp == DEFAULT_END


def test_replay_rejects_out_of_order_frames():
    later = replay_frame(end_time=DEFAULT_END + timedelta(minutes=5))
    earlier = replay_frame(end_time=DEFAULT_END)
    with pytest.raises(ValueError):
        run_replay(engine(), [later, earlier])


def test_series_refuses_candles_after_the_evaluation_instant():
    frame = replay_frame()
    with pytest.raises(ValueError):
        MarketSeries("XAUUSD", "M1", frame.m1.candles, DEFAULT_END - timedelta(minutes=30))


def test_reprocessing_the_same_candle_yields_no_duplicate_signal():
    frame = replay_frame()
    results = run_replay(engine(), [frame, frame])
    assert results[0].selected
    assert not results[1].selected
    duplicates = [item for item in results[1].rejected + results[1].not_selected
                  if RejectionReason.DUPLICATE_SIGNAL in item.rejection_reasons]
    assert duplicates


def test_portfolio_replay_groups_one_decision_per_instant():
    xau = replay_frame("XAUUSD")
    btc = replay_frame("BTCUSD")
    results = run_portfolio_replay(engine(), [xau, btc])
    assert len(results) == 1
    assert results[0].evaluation_time == DEFAULT_END
    assert len(results[0].results) == 2
    assert len(results[0].selected) <= 1


def test_portfolio_replay_rejects_duplicate_symbols_at_one_instant():
    frame = replay_frame("XAUUSD")
    with pytest.raises(ValueError):
        run_portfolio_replay(engine(), [frame, frame])


def test_frame_requires_matching_symbols():
    frame = replay_frame("XAUUSD")
    with pytest.raises(ValueError):
        ReplayFrame(frame.snapshot, frame.m1, MarketSeries("BTCUSD", "M5", frame.m5.candles,
                                                           DEFAULT_END))


def test_replay_metadata_version_is_carried_on_the_candidate():
    frame = replay_frame()
    candidate = run_replay(engine(), [frame])[0].selected[0]
    assert candidate.metadata_version == "1"
    assert candidate.strategy_version
    assert candidate.config_version
