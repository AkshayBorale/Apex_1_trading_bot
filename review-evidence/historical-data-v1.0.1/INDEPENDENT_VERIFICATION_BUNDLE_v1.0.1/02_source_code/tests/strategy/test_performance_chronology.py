"""STRAT-09: chronological statistics are order-independent and validated."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.strategy.enums import Direction, OutcomeResult, Session
from app.strategy.evaluation import TradeOutcome, cost_sensitivity, summarize

D = Decimal
UTC = timezone.utc
BASE = datetime(2026, 1, 6, 0, 0, tzinfo=UTC)


def outcome(signal_id, gross_r, resolved_at, result=OutcomeResult.TARGET_FIRST,
            cost_r=D("0"), resolved=True):
    return TradeOutcome(
        signal_id=signal_id,
        candidate_id="CAND_" + signal_id,
        symbol="XAUUSD",
        strategy="BREAKOUT",
        direction=Direction.BUY,
        regime="RANGE",
        session=Session.ASIA,
        entry=D("100"),
        stop=D("99"),
        target=D("103"),
        risk_distance=D("1"),
        result=result if resolved else OutcomeResult.NEITHER,
        gross_r_multiple=gross_r,
        cost_r=cost_r,
        r_multiple=gross_r - cost_r,
        mfe_r=gross_r,
        mae_r=D("0"),
        bars_held=1,
        evaluation_time=BASE,
        resolved_at=resolved_at if resolved else None,
    )


def loss(signal_id, minutes, cost_r=D("0")):
    return outcome(signal_id, D("-1"), BASE + timedelta(minutes=minutes),
                   OutcomeResult.STOP_FIRST, cost_r)


def win(signal_id, minutes, cost_r=D("0")):
    return outcome(signal_id, D("3"), BASE + timedelta(minutes=minutes),
                   OutcomeResult.TARGET_FIRST, cost_r)


def sequence():
    return [win("A", 1), loss("B", 2), loss("C", 3), loss("D", 4), win("E", 5)]


def test_chronology_is_independent_of_input_order():
    ordered = sequence()
    reversed_order = list(reversed(sequence()))
    shuffled = [ordered[2], ordered[0], ordered[4], ordered[1], ordered[3]]
    baseline = summarize(ordered)
    for other in (reversed_order, shuffled):
        summary = summarize(other)
        assert summary.expectancy_r == baseline.expectancy_r
        assert summary.max_drawdown_r == baseline.max_drawdown_r
        assert summary.max_consecutive_losses == baseline.max_consecutive_losses
        assert summary.profit_factor == baseline.profit_factor
        assert summary.wins == baseline.wins and summary.losses == baseline.losses


def test_drawdown_and_loss_streak_use_resolved_chronology():
    summary = summarize(sequence())
    assert summary.max_drawdown_r == D("3")
    assert summary.max_consecutive_losses == 3
    assert summary.expectancy_r == D("0.6")


def test_equal_resolution_timestamps_break_ties_by_signal_id():
    first = win("A", 1)
    second = loss("B", 1)
    forward = summarize([first, second])
    backward = summarize([second, first])
    assert forward.max_drawdown_r == backward.max_drawdown_r == D("1")
    assert forward.max_consecutive_losses == backward.max_consecutive_losses == 1


def test_unresolved_outcomes_are_separate_and_do_not_change_sequences():
    baseline = summarize(sequence())
    unresolved = outcome("U", D("0"), None, resolved=False)
    summary = summarize(sequence() + [unresolved])
    assert summary.trades == baseline.trades + 1
    assert summary.resolved == baseline.resolved
    assert summary.unresolved == 1
    assert summary.wins == baseline.wins and summary.losses == baseline.losses
    assert summary.max_drawdown_r == baseline.max_drawdown_r
    assert summary.max_consecutive_losses == baseline.max_consecutive_losses


def test_duplicate_outcome_identity_is_rejected():
    with pytest.raises(ValueError, match="DUPLICATE_OUTCOME_IDENTITY"):
        summarize([win("A", 1), win("A", 2)])


def test_resolved_outcome_without_a_timestamp_is_rejected():
    broken = outcome("A", D("3"), None, OutcomeResult.TARGET_FIRST)
    with pytest.raises(ValueError, match="RESOLVED_OUTCOME_WITHOUT_TIMESTAMP"):
        summarize([broken])


def test_non_utc_resolution_timestamp_is_rejected():
    offset = timezone(timedelta(hours=5))
    broken = outcome("A", D("3"), (BASE + timedelta(minutes=1)).astimezone(offset))
    with pytest.raises(ValueError, match="OUTCOME_TIMESTAMP_NOT_UTC"):
        summarize([broken])


def test_invalid_identity_is_rejected():
    with pytest.raises(ValueError, match="OUTCOME_MISSING_IDENTITY"):
        summarize([win("", 1)])


def test_cost_sensitivity_reduces_expectancy_monotonically():
    outcomes = [win("A", 1, D("0.1")), loss("B", 2, D("0.1")), win("C", 3, D("0.1"))]
    sensitivity = cost_sensitivity(outcomes)
    assert set(sensitivity) == {"0", "1", "2", "3"}
    assert sensitivity["0"] > sensitivity["1"] > sensitivity["2"] > sensitivity["3"]


def test_negative_cost_is_rejected():
    assert summarize([win("A", 1)], D("0")).expectancy_r == D("3")
    with pytest.raises(ValueError):
        summarize([win("A", 1)], D("-1"))
