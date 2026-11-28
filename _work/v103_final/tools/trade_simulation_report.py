#!/usr/bin/env python3
"""Generate the deterministic SYNTHETIC Trade Simulation Engine v1.0.3-final report.

The feed, prices, symbol specifications and approvals below are explicit
synthetic research fixtures labelled `RESEARCH_SYNTHETIC`.  They are not broker
data, not Foundation execution authority and not evidence of profitability.

Approval equity is the simulator's own realised-equity snapshot at the signal's
approval time, so the fixture is solved to a fixed point before reporting: a
synthetic approval that names the wrong equity is rejected by design.
No network, broker, MT5 or execution path is used.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.market_data.models import SymbolMetadata
from app.models import RiskDecision
from app.simulation.engine import TradeSimulationEngine
from app.simulation.enums import ApprovalOrigin
from app.simulation.models import CostSchedule, Ohlc, QuoteBar, RiskApproval
from app.simulation.reporting import render_markdown, summarize
from app.strategy.enums import (
    CandidateStatus,
    Direction,
    QualityGrade,
    Regime,
    StrategyType,
)
from app.strategy.models import StrategySignal

UTF = timezone.utc
DAY = datetime(2026, 1, 6, 0, 0, tzinfo=UTF)
SOURCE = "SYNTHETIC_SIMULATION_FIXTURE"

SPECS = {
    "XAUUSD": dict(base=Decimal("2000"), spread=Decimal("0.20"), contract=Decimal("100"),
                   tick=Decimal("0.01"), base_currency="XAU"),
    "BTCUSD": dict(base=Decimal("60000"), spread=Decimal("5"), contract=Decimal("1"),
                   tick=Decimal("0.01"), base_currency="BTC"),
    "ETHUSD": dict(base=Decimal("3000"), spread=Decimal("0.5"), contract=Decimal("1"),
                   tick=Decimal("0.01"), base_currency="ETH"),
}


def metadata(symbol: str) -> SymbolMetadata:
    spec = SPECS[symbol]
    return SymbolMetadata(
        broker_symbol=symbol, canonical_symbol=symbol,
        base_currency=spec["base_currency"], quote_currency="USD",
        profit_currency="USD", contract_size=spec["contract"],
        tick_size=spec["tick"], tick_value=spec["tick"] * spec["contract"],
        digits=2, volume_min=Decimal("0.01"), volume_max=Decimal("50"),
        volume_step=Decimal("0.01"), calculation_mode="FOREX",
        trading_status="FULL", source=SOURCE,
        effective_timestamp=datetime(2025, 1, 1, tzinfo=UTF),
        account_currency="USD", version="1",
    )


def bar(symbol: str, minute: int, mid_open, mid_high, mid_low, mid_close) -> QuoteBar:
    start = DAY + timedelta(minutes=minute)
    spec = SPECS[symbol]
    half = spec["spread"] / Decimal(2)
    mid_open = Decimal(mid_open); mid_high = Decimal(mid_high)
    mid_low = Decimal(mid_low); mid_close = Decimal(mid_close)
    bid = Ohlc(mid_open - half, mid_high - half, mid_low - half, mid_close - half)
    ask = Ohlc(mid_open + half, mid_high + half, mid_low + half, mid_close + half)
    return QuoteBar(symbol, start, start + timedelta(minutes=1), bid=bid, ask=ask,
                    mid=Ohlc(mid_open, mid_high, mid_low, mid_close), source=SOURCE)


def flat_feed(minutes: int = 960):
    feed = {}
    for symbol, spec in SPECS.items():
        base = spec["base"]
        feed[symbol] = [bar(symbol, index, base, base, base, base)
                        for index in range(minutes)]
    return feed


def set_bar(feed, symbol, minute, open_, high, low, close):
    feed[symbol][minute] = bar(symbol, minute, open_, high, low, close)


def signal(symbol, direction, entry, stop, target, minute, strategy, regime, grade):
    evaluation = DAY + timedelta(minutes=minute)
    risk = abs(Decimal(entry) - Decimal(stop))
    reward = abs(Decimal(target) - Decimal(entry))
    digest = f"{symbol}|{direction.value}|{minute}|{entry}"
    return StrategySignal(
        signal_id="SIG_SYN_" + __import__("hashlib").sha256(
            digest.encode()).hexdigest()[:24],
        strategy_version="1.0.1",
        config_version="apex-strategy-config-1.0.1",
        scoring_version="quality-score-1.0.0",
        symbol=symbol, strategy_type=strategy, direction=direction,
        regime=regime, evaluation_time=evaluation,
        source_snapshot_timestamp=evaluation,
        source_snapshot_quality="HEALTHY", metadata_version="1",
        entry_reference=Decimal(entry), stop_loss=Decimal(stop),
        take_profit=Decimal(target), risk_distance=risk, reward_distance=reward,
        reward_risk_ratio=reward / risk, quality_score=Decimal("88"),
        quality_grade=grade, confirmation_reasons=("SYNTHETIC",),
        status=CandidateStatus.SELECTED, candidate_id="CAND_SYNTHETIC",
    )


def approval(item: StrategySignal, equity: Decimal) -> RiskApproval:
    decision = RiskDecision(
        approved=True, reason="SYNTHETIC research approval (not execution authority)",
        risk_percent=0.5, daily_drawn_percent=0.0, concurrent_positions=0,
        trades_today=0, loss_streak=0, should_pause=False,
        foreign_position_blocked=False, min_lot_skipped=False,
        spread_guard_failed=False, symbol_invalid=False, intent_id=item.signal_id,
    )
    return RiskApproval(
        signal_id=item.signal_id, decision=decision, volume=Decimal("0.01"),
        equity=equity, account_currency="USD",
        source="SYNTHETIC_RESEARCH_POLICY", approved_at=item.evaluation_time,
        origin=ApprovalOrigin.RESEARCH_SYNTHETIC,
    )


def build_scenario():
    feed = flat_feed()
    half_xau = SPECS["XAUUSD"]["spread"] / Decimal(2)
    half_btc = SPECS["BTCUSD"]["spread"] / Decimal(2)
    half_eth = SPECS["ETHUSD"]["spread"] / Decimal(2)

    # 1. XAUUSD breakout: entry at the ask, target reached on the bid.
    xau_entry = Decimal("2000.10")
    set_bar(feed, "XAUUSD", 540, Decimal("2000"), Decimal("2000.2"),
            Decimal("1999.8"), Decimal("2000"))
    set_bar(feed, "XAUUSD", 541, Decimal("2010"), Decimal("2021"),
            Decimal("2009"), Decimal("2020"))
    s1 = signal("XAUUSD", Direction.BUY, xau_entry, "1990.10", "2020.10", 540,
                StrategyType.BREAKOUT, Regime.BREAKOUT_CONFIRMED, QualityGrade.A)

    # 2. BTCUSD trend: stop-out.
    btc_entry = Decimal("60000") + half_btc
    set_bar(feed, "BTCUSD", 660, Decimal("60000"), Decimal("60010"),
            Decimal("59990"), Decimal("60000"))
    set_bar(feed, "BTCUSD", 661, Decimal("60000"), Decimal("60010"),
            Decimal("59900"), Decimal("59910"))
    s2 = signal("BTCUSD", Direction.BUY, btc_entry, "59902.50", "60202.50", 660,
                StrategyType.TREND_CONTINUATION, Regime.TREND_BULLISH, QualityGrade.B)

    # 3. BTCUSD same-candle stop and target: conservative stop.
    set_bar(feed, "BTCUSD", 721, Decimal("60000"), Decimal("60010"),
            Decimal("59990"), Decimal("60000"))
    set_bar(feed, "BTCUSD", 722, Decimal("60000"), Decimal("60210"),
            Decimal("59890"), Decimal("60000"))
    s3 = signal("BTCUSD", Direction.BUY, btc_entry, "59902.50", "60202.50", 721,
                StrategyType.MOMENTUM_CONTINUATION, Regime.BREAKOUT_CONFIRMED,
                QualityGrade.B)

    # 4. ETHUSD range reversal: short target on the ask.
    eth_entry = Decimal("3000") - half_eth
    set_bar(feed, "ETHUSD", 780, Decimal("3000"), Decimal("3001"),
            Decimal("2999"), Decimal("3000"))
    set_bar(feed, "ETHUSD", 781, Decimal("2990"), Decimal("2991"),
            Decimal("2958"), Decimal("2959"))
    s4 = signal("ETHUSD", Direction.SELL, eth_entry, "3019.75", "2959.75", 780,
                StrategyType.RANGE_REVERSAL, Regime.RANGE, QualityGrade.B)

    # 5. ETHUSD unresolved at the end of the feed.
    eth_long = Decimal("3000") + half_eth
    set_bar(feed, "ETHUSD", 840, Decimal("3000"), Decimal("3001"),
            Decimal("2999"), Decimal("3000"))
    s5 = signal("ETHUSD", Direction.BUY, eth_long, "2990.25", "3020.25", 840,
                StrategyType.RANGE_REVERSAL, Regime.RANGE, QualityGrade.B)

    signals = [s1, s2, s3, s4, s5, s4]        # duplicate signal is rejected
    schedule = CostSchedule()                  # spread observed; other costs unavailable
    return (signals, {key: tuple(value) for key, value in feed.items()},
            {symbol: metadata(symbol) for symbol in SPECS}, schedule)


def equity_ledger(signals, result, initial_equity=Decimal("10000")):
    """Simulation equity at each signal's evaluation time, from closed trades."""
    ledger = {}
    for item in signals:
        value = initial_equity
        for trade in result.trades:
            if trade.resolved and trade.exit_time <= item.evaluation_time:
                value += trade.net_pnl
        ledger[item.signal_id] = value
    return ledger


def solve_approvals(signals, feed, metadata_map, schedule,
                    initial_equity=Decimal("10000"), limit=20):
    """Converge synthetic approval equity onto the simulator's own ledger."""
    unique = signals[:5]
    equities = {item.signal_id: initial_equity for item in unique}
    result = None
    for _ in range(limit):
        approvals = {item.signal_id: approval(item, equities[item.signal_id])
                     for item in unique}
        result = TradeSimulationEngine().run(
            signals, feed, metadata_map, approvals, initial_equity, schedule)
        ledger = equity_ledger(unique, result, initial_equity)
        if ledger == equities:
            return result, approvals
        equities = ledger
    raise SystemExit("SIMULATION EQUITY FIXED POINT: FAIL")


def main() -> int:
    signals, feed, metadata_map, schedule = build_scenario()
    first, approvals = solve_approvals(signals, feed, metadata_map, schedule)
    second = TradeSimulationEngine().run(signals, feed, metadata_map, approvals,
                                         Decimal("10000"), schedule)
    identical = (first.digest() == second.digest()
                 and first.trades == second.trades
                 and first.events == second.events
                 and first.rejections == second.rejections)
    if not identical:
        print("SIMULATION DETERMINISM: FAIL")
        return 1

    reports = ROOT / "reports"
    reports.mkdir(exist_ok=True)
    payload = summarize(first)
    (reports / "simulation_synthetic_report.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (reports / "SIMULATION_SYNTHETIC_REPORT.md").write_text(
        render_markdown(first), encoding="utf-8")
    (reports / "SIMULATION_DETERMINISM_REPORT.txt").write_text(
        "Trade Simulation Engine v1.0.3-final - determinism check\n"
        f"result_digest={first.digest()}\n"
        f"rerun_digest={second.digest()}\n"
        f"trades={len(first.trades)} events={len(first.events)} "
        f"rejections={len(first.rejections)}\n"
        "identical_trades_events_rejections=" + str(identical) + "\n"
        "only generated wall-clock values are absent from the result; no timestamps are read.\n",
        encoding="utf-8")
    print("SIMULATION SYNTHETIC REPORT: PASS")
    print(f"digest={first.digest()}")
    print(f"signals={first.signals_received} entries={len(first.trades)} "
          f"resolved={len(first.resolved_trades)} unresolved={len(first.unresolved_trades)} "
          f"rejections={len(first.rejections)}")
    print(f"rejection_reasons={payload['rejection_reasons']}")
    print("reports=reports/simulation_synthetic_report.json,"
          "reports/SIMULATION_SYNTHETIC_REPORT.md,"
          "reports/SIMULATION_DETERMINISM_REPORT.txt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
