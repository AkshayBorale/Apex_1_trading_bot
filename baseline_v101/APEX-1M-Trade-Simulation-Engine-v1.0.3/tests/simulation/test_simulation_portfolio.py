from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from app.simulation.engine import TradeSimulationEngine
from app.simulation.enums import RejectionCode, TradeResult
from app.simulation.models import CostSchedule, Ohlc
from tests.simulation.support import (
    approval, bidask_bar, default_metadata, flat_bars, make_signal, mid_bar,
)
from tests.strategy.support import DEFAULT_END

D = Decimal
ZERO_COST = CostSchedule(mid_spread=D("0"), mid_spread_source="TEST_OBSERVED_ZERO")


def run(signals, bars, equity=D("10000"), equities=None, volume=D("0.01")):
    """Equity snapshots are explicit: each approval names the equity it saw."""
    equities = equities or {}
    approvals = {
        item.signal_id: approval(
            item, volume=D(str(volume)),
            equity=D(str(equities.get(item.signal_id, equity))))
        for item in signals
    }
    return TradeSimulationEngine().run(
        signals, {"XAUUSD": bars}, {"XAUUSD": default_metadata()},
        approvals, equity, ZERO_COST,
    )


def test_one_active_position_blocks_overlapping_signals():
    first = make_signal(evaluation=DEFAULT_END, entry=D("2000"), stop=D("1990"),
                        target=D("2020"))
    second = make_signal(evaluation=DEFAULT_END + timedelta(minutes=2),
                         entry=D("2000"), stop=D("1990"), target=D("2020"))
    result = run([first, second], flat_bars("XAUUSD", DEFAULT_END, 5))
    assert len(result.trades) == 1
    assert result.trades[0].result is TradeResult.OPEN
    assert result.rejections[0].reason is RejectionCode.POSITION_ALREADY_OPEN


def test_five_entries_per_utc_day_and_sixth_is_rejected():
    signals = []
    bars = list(flat_bars("XAUUSD", DEFAULT_END, 70))
    equities = {}
    for index in range(6):
        evaluation = DEFAULT_END + timedelta(minutes=index * 10)
        signal = make_signal(evaluation=evaluation, entry=D("2000"), stop=D("1990"),
                             target=D("2020"))
        signals.append(signal)
        equities[signal.signal_id] = D("10000") + D("20") * index
        target_start = evaluation + timedelta(minutes=2)
        position = int((target_start - DEFAULT_END).total_seconds() // 60)
        bars[position] = mid_bar("XAUUSD", target_start, D("2000"), D("2021"),
                                 D("1999"), D("2020"))
    result = run(signals, tuple(bars), equities=equities)
    assert len(result.trades) == 5
    assert [item.reason for item in result.rejections] == [RejectionCode.DAILY_TRADE_LIMIT]


def _gap_loss_bars():
    bars = list(flat_bars("XAUUSD", DEFAULT_END, 40))
    for minute in (2, 12, 22):
        start = DEFAULT_END + timedelta(minutes=minute)
        bars[minute] = mid_bar("XAUUSD", start, D("1980"), D("1981"),
                               D("1979"), D("1980"))
    return tuple(bars)


def test_two_one_percent_gap_losses_trigger_the_daily_drawdown_lock():
    signals = [make_signal(evaluation=DEFAULT_END + timedelta(minutes=offset),
                           entry=D("2000"), stop=D("1990"), target=D("2020"))
               for offset in (0, 10, 20, 30)]
    equities = {item.signal_id: D("10000") - D("80") * index
                for index, item in enumerate(signals)}
    result = run(signals, _gap_loss_bars(), equities=equities, volume=D("0.04"))
    assert [item.result for item in result.trades] == [TradeResult.STOP_GAP] * 3
    assert result.final_equity == D("9760.00")
    assert result.rejections[0].reason is RejectionCode.DAILY_DRAWDOWN_LOCK


def test_three_losses_trigger_the_thirty_minute_cooldown():
    signals = [make_signal(evaluation=DEFAULT_END + timedelta(minutes=offset),
                           entry=D("2000"), stop=D("1990"), target=D("2020"))
               for offset in (0, 5, 10, 20)]
    bars = list(flat_bars("XAUUSD", DEFAULT_END, 40))
    for minute in (2, 7, 12):
        start = DEFAULT_END + timedelta(minutes=minute)
        bars[minute] = mid_bar("XAUUSD", start, D("1995"), D("1996"),
                               D("1989"), D("1990"))
    equities = {item.signal_id: D("10000") - D("40") * index
                for index, item in enumerate(signals)}
    result = run(signals, tuple(bars), equities=equities, volume=D("0.04"))
    assert len(result.trades) == 3
    assert all(item.result is TradeResult.STOP for item in result.trades)
    assert result.rejections[0].reason is RejectionCode.LOSS_STREAK_COOLDOWN
