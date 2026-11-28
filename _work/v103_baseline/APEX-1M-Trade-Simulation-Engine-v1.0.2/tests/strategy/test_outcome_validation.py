"""STRAT-03: outcome tracking validates the complete forward sequence."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.market_data.models import CandleStatus
from app.strategy.config import DEFAULT_PROFILES, StrategyConfig
from app.strategy.engine import StrategyEngine
from app.strategy.enums import OutcomeResult
from app.strategy.evaluation import track_outcome, validate_forward_candles
from app.strategy.signals import build_signal
from tests.strategy.support import candle, trend_context

D = Decimal


def signal_fixture():
    ctx = trend_context()
    engine = StrategyEngine(StrategyConfig(profiles=dict(DEFAULT_PROFILES)))
    candidate = engine.evaluate_context(ctx).selected[0]
    return build_signal(candidate)


def forward(signal, index, high, low, open_=None, close=None, symbol=None, timeframe="M1"):
    start = signal.evaluation_time + timedelta(minutes=index)
    open_ = signal.entry_reference if open_ is None else open_
    close = open_ if close is None else close
    return candle(symbol or signal.symbol, timeframe, start, open_, high, low, close)


def target_candle(signal, index=0):
    return forward(signal, index, signal.take_profit, signal.entry_reference - D("0.10"))


def stop_candle(signal, index=0):
    return forward(signal, index, signal.entry_reference + D("0.10"), signal.stop_loss)


def both_candle(signal, index=0):
    return forward(signal, index, signal.take_profit, signal.stop_loss)


def neutral_candle(signal, index=0):
    return forward(signal, index, signal.entry_reference + D("0.05"),
                   signal.entry_reference - D("0.05"))


# ── Valid sequences and classifications ───────────────────────────────────
def test_first_candle_starting_exactly_at_signal_time_is_accepted():
    signal = signal_fixture()
    candles = (target_candle(signal),)
    assert validate_forward_candles(signal, candles) == candles
    outcome = track_outcome(signal, candles)
    assert outcome.bars_held == 1


def test_target_only_is_target_first():
    signal = signal_fixture()
    outcome = track_outcome(signal, (target_candle(signal),))
    assert outcome.result is OutcomeResult.TARGET_FIRST
    assert outcome.resolved


def test_stop_only_is_stop_first():
    signal = signal_fixture()
    outcome = track_outcome(signal, (stop_candle(signal),), cost_r=D("0.05"))
    assert outcome.result is OutcomeResult.STOP_FIRST
    assert outcome.gross_r_multiple == D("-1")
    assert outcome.r_multiple == D("-1.05")


def test_both_touched_in_one_candle_is_conservatively_a_stop():
    signal = signal_fixture()
    outcome = track_outcome(signal, (both_candle(signal),))
    assert outcome.result is OutcomeResult.BOTH_SAME_CANDLE
    assert outcome.gross_r_multiple == D("-1")


def test_neither_level_is_unresolved():
    signal = signal_fixture()
    outcome = track_outcome(signal, (neutral_candle(signal),))
    assert outcome.result is OutcomeResult.NEITHER
    assert not outcome.resolved
    assert outcome.resolved_at is None


def test_horizon_stops_evaluation():
    signal = signal_fixture()
    candles = (neutral_candle(signal, 0), stop_candle(signal, 1))
    assert track_outcome(signal, candles, horizon=1).result is OutcomeResult.NEITHER
    assert track_outcome(signal, candles, horizon=2).result is OutcomeResult.STOP_FIRST


# ── Invalid sequences ─────────────────────────────────────────────────────
def test_wrong_symbol_is_rejected():
    signal = signal_fixture()
    with pytest.raises(ValueError, match="OUTCOME_SYMBOL_MISMATCH"):
        track_outcome(signal, (forward(signal, 0, signal.take_profit,
                                       signal.entry_reference, symbol="BTCUSD"),))


def test_wrong_timeframe_is_rejected():
    signal = signal_fixture()
    with pytest.raises(ValueError, match="OUTCOME_TIMEFRAME_MISMATCH"):
        track_outcome(signal, (forward(signal, 0, signal.take_profit,
                                       signal.entry_reference, timeframe="M5"),))


def test_incomplete_candle_is_rejected():
    signal = signal_fixture()
    with pytest.raises(ValueError, match="OUTCOME_INCOMPLETE_CANDLE"):
        track_outcome(signal, (replace(target_candle(signal), status=CandleStatus.INCOMPLETE),))


def test_candle_starting_before_the_signal_is_rejected():
    signal = signal_fixture()
    early = forward(signal, -1, signal.take_profit, signal.entry_reference)
    assert early.end_time == signal.evaluation_time  # it ended after the signal began
    with pytest.raises(ValueError, match="OUTCOME_CANDLE_BEFORE_SIGNAL"):
        track_outcome(signal, (early,))


def test_duplicate_candle_is_rejected():
    signal = signal_fixture()
    item = neutral_candle(signal)
    with pytest.raises(ValueError, match="OUTCOME_DUPLICATE_CANDLE|OUTCOME_OVERLAP_OR_UNSORTED"):
        track_outcome(signal, (item, item))


def test_unsorted_sequence_is_rejected():
    signal = signal_fixture()
    with pytest.raises(ValueError, match="OUTCOME_OVERLAP_OR_UNSORTED"):
        track_outcome(signal, (neutral_candle(signal, 1), neutral_candle(signal, 0)))


def test_non_utc_timestamps_are_rejected():
    signal = signal_fixture()
    offset = timezone(timedelta(hours=5))
    start = signal.evaluation_time.astimezone(offset)
    item = candle(signal.symbol, "M1", start, signal.entry_reference,
                  signal.entry_reference + D("0.1"), signal.entry_reference - D("0.1"),
                  signal.entry_reference)
    with pytest.raises(ValueError, match="OUTCOME_TIMESTAMP_NOT_UTC"):
        track_outcome(signal, (item,))


def test_naive_timestamp_is_rejected_at_the_model_boundary():
    signal = signal_fixture()
    with pytest.raises(ValueError):
        candle(signal.symbol, "M1", datetime(2026, 1, 6, 12, 0), signal.entry_reference,
               signal.entry_reference + D("0.1"), signal.entry_reference - D("0.1"),
               signal.entry_reference)


def test_invalid_ohlc_is_rejected_at_the_model_boundary():
    signal = signal_fixture()
    with pytest.raises(ValueError):
        candle(signal.symbol, "M1", signal.evaluation_time, D("100"), D("99"),
               D("98"), D("98.5"))


def test_sequence_container_is_required():
    signal = signal_fixture()
    with pytest.raises(ValueError, match="OUTCOME_SEQUENCE_REQUIRED"):
        track_outcome(signal, 42)
