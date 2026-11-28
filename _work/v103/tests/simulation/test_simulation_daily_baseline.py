"""SIM-03 — daily drawdown starts at the UTC day boundary (v1.0.1)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.simulation.engine import TradeSimulationEngine
from app.simulation.enums import RejectionCode, TradeResult
from app.simulation.models import CostSchedule
from tests.simulation.support import approval, default_metadata, make_signal, mid_bar

D = Decimal
UTC = timezone.utc
DAY1 = datetime(2026, 1, 6, tzinfo=UTC)
ZERO_COST = CostSchedule(mid_spread=D("0"), mid_spread_source="TEST_OBSERVED_ZERO")


def build(overrides):
    """One-minute bars covering 23:20 through 00:30 UTC (day 1 into day 2)."""
    bars = []
    for minute in range(23 * 60 + 20, 24 * 60 + 31):
        start = DAY1 + timedelta(minutes=minute)
        spec = overrides.get(minute, ("2000", "2000", "2000", "2000"))
        bars.append(mid_bar("XAUUSD", start, D(spec[0]), D(spec[1]),
                            D(spec[2]), D(spec[3])))
    return bars


def signal_at(minute, target="2020"):
    return make_signal(evaluation=DAY1 + timedelta(minutes=minute),
                       entry=D("2000"), stop=D("1990"), target=D(target))


def run(signals, overrides, equities, volumes=None):
    volumes = volumes or {}
    approvals = {
        item.signal_id: approval(
            item, equity=D(str(equities[item.signal_id])),
            volume=D(str(volumes.get(item.signal_id, "0.01"))))
        for item in signals
    }
    return TradeSimulationEngine().run(
        signals, {"XAUUSD": build(overrides)}, {"XAUUSD": default_metadata()},
        approvals, D("10000"), ZERO_COST,
    )


def test_loss_closed_after_midnight_locks_the_new_utc_day():
    # Opened 23:57 on day 1, gapped through the stop at 00:00 on day 2 (-2.2%).
    first = signal_at(23 * 60 + 57)
    second = signal_at(24 * 60 + 5)
    result = run([first, second], {24 * 60: ("1780", "1781", "1779", "1780")},
                 {first.signal_id: "10000", second.signal_id: "9780"})
    assert [item.result for item in result.trades] == [TradeResult.STOP_GAP]
    assert result.trades[0].net_pnl == D("-220")
    assert [item.reason for item in result.rejections] == [
        RejectionCode.DAILY_DRAWDOWN_LOCK]
    assert len(result.trades) == 1


def test_profit_closed_after_midnight_does_not_lock_the_new_day():
    first = signal_at(23 * 60 + 57)
    second = signal_at(24 * 60 + 5)
    result = run([first, second], {24 * 60: ("2400", "2401", "2399", "2400"),
                                   24 * 60 + 6: ("2000", "2021", "1999", "2020")},
                 {first.signal_id: "10000", second.signal_id: "10400"})
    assert [item.result for item in result.trades] == [
        TradeResult.TARGET_GAP, TradeResult.TARGET]
    assert result.rejections == ()
    assert result.final_equity == D("10420")


def test_a_loss_that_starts_the_day_locked_stays_locked_all_day():
    win = signal_at(23 * 60 + 30)
    crossing = signal_at(23 * 60 + 57)
    after_first = signal_at(24 * 60 + 5)
    after_second = signal_at(24 * 60 + 15)
    after_third = signal_at(24 * 60 + 25)
    signals = [win, crossing, after_first, after_second, after_third]
    equities = {win.signal_id: "10000", crossing.signal_id: "10020",
                after_first.signal_id: "9800", after_second.signal_id: "9800",
                after_third.signal_id: "9800"}
    result = run(signals, {23 * 60 + 31: ("2000", "2021", "1999", "2020"),
                           24 * 60: ("1780", "1781", "1779", "1780")}, equities)
    assert len(result.trades) == 2
    assert [item.reason for item in result.rejections] == [
        RejectionCode.DAILY_DRAWDOWN_LOCK] * 3
    assert result.final_equity == D("9800")


def test_signals_before_and_after_midnight_use_the_same_day_boundary():
    before = signal_at(23 * 60 + 40)
    crossing = signal_at(23 * 60 + 57)
    after = signal_at(24 * 60 + 5)
    result = run([before, crossing, after],
                 {23 * 60 + 41: ("2000", "2021", "1999", "2020"),
                  24 * 60: ("1780", "1781", "1779", "1780")},
                 {before.signal_id: "10000", crossing.signal_id: "10020",
                  after.signal_id: "9800"})
    assert [item.signal_id for item in result.trades] == [
        before.signal_id, crossing.signal_id]
    assert result.trades[0].entry_time.date() == DAY1.date()
    assert result.trades[1].exit_time.date() == (DAY1 + timedelta(days=1)).date()
    assert result.rejections[0].reason is RejectionCode.DAILY_DRAWDOWN_LOCK


def test_midnight_entry_and_exit_are_deterministic():
    # A trade closing exactly at 00:00 belongs to the new day for drawdown.
    first = signal_at(23 * 60 + 57)
    second = signal_at(24 * 60 + 0)
    result = run([first, second], {24 * 60: ("1780", "1781", "1779", "1780")},
                 {first.signal_id: "10000", second.signal_id: "9780"})
    assert result.trades[0].exit_time == DAY1 + timedelta(days=1)
    assert result.rejections[0].reason is RejectionCode.DAILY_DRAWDOWN_LOCK


def test_repeated_and_reversed_replay_gives_identical_daily_decisions():
    win = signal_at(23 * 60 + 30)
    crossing = signal_at(23 * 60 + 57)
    after_first = signal_at(24 * 60 + 5)
    after_second = signal_at(24 * 60 + 15)
    signals = [win, crossing, after_first, after_second]
    equities = {win.signal_id: "10000", crossing.signal_id: "10020",
                after_first.signal_id: "9800", after_second.signal_id: "9800"}
    overrides = {23 * 60 + 31: ("2000", "2021", "1999", "2020"),
                 24 * 60: ("1780", "1781", "1779", "1780")}
    first = run(signals, overrides, equities)
    again = run(signals, overrides, equities)
    reversed_run = run(list(reversed(signals)), overrides, equities)
    assert first.digest() == again.digest() == reversed_run.digest()
    assert first.trades == reversed_run.trades
    assert first.rejections == reversed_run.rejections
    assert first.final_equity == reversed_run.final_equity
