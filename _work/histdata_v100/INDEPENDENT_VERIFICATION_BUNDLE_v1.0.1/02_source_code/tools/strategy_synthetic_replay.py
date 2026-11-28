"""SYNTHETIC multi-day replay for the APEX-1M Strategy Engine.

This tool is an offline measurement harness, not a backtest of broker data. It
generates a deterministic synthetic M1/M5 path for the three configured
instruments, runs the real scanner on every completed M1 candle, tracks each
selected candidate forward with the real outcome tracker, and writes a machine
readable plus a human readable report.

Everything about the output is SYNTHETIC. It contains no broker prices, no
commission and no slippage data, so it must never be presented as evidence of
live profitability.

Usage:
    python3 tools/strategy_synthetic_replay.py [--days 20] [--out reports]
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from bisect import bisect_right
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.market_data.models import (  # noqa: E402
    CandleStatus,
    DataQuality,
    MarketCandle,
    MarketMode,
    MarketSnapshot,
    MarketTick,
    QualityState,
    SpreadMetrics,
    SymbolMetadata,
)
from app.strategy.config import DEFAULT_PROFILES, StrategyConfig  # noqa: E402
from app.strategy.engine import StrategyEngine  # noqa: E402
from app.strategy.evaluation import (  # noqa: E402
    build_report,
    candidate_frequency,
    cost_sensitivity,
    rejection_breakdown,
    summarize,
    track_outcome,
)
from app.strategy.models import MarketSeries  # noqa: E402
from app.strategy.signals import build_signal  # noqa: E402

UTC = timezone.utc
D = Decimal
SOURCE = "SYNTHETIC_GENERATOR"
START = datetime(2026, 1, 5, 0, 0, tzinfo=UTC)
BARS_PER_DAY = 960          # 16-hour active session, 1-minute bars
HORIZON_BARS = 60
WARMUP_M1 = 250
WARMUP_M5 = 90

SPECS = {
    "XAUUSD": dict(base=D("2000"), vol=D("0.35"), spread=D("0.12"), tick=D("0.01"),
                   digits=2, contract=D("100"), currency="XAU"),
    "BTCUSD": dict(base=D("60000"), vol=D("9"), spread=D("0.40"), tick=D("0.01"),
                   digits=2, contract=D("1"), currency="BTC"),
    "ETHUSD": dict(base=D("3000"), vol=D("0.55"), spread=D("0.10"), tick=D("0.01"),
                   digits=2, contract=D("1"), currency="ETH"),
}

# One dominant regime per session, cycling through five session types. A real
# instrument does not change regime ten times a day, so neither does the
# generator: density matters for how honest the frequency report is.
DAY_SCRIPTS = (
    (("RANGE", 760, 0.0, 0.60), ("COMPRESSION", 60, 0.0, 0.35),
     ("BREAKOUT_UP", 140, 2.2, 1.20)),
    (("TREND_UP", 820, 1.0, 1.0), ("RANGE", 140, 0.0, 0.60)),
    (("TREND_DOWN", 820, -1.0, 1.0), ("RANGE", 140, 0.0, 0.60)),
    (("COMPRESSION", 300, 0.0, 0.35), ("BREAKOUT_DOWN", 300, -2.2, 1.20),
     ("TREND_DOWN", 360, -1.0, 1.0)),
    (("SHOCK", 60, 0.0, 2.6), ("RANGE", 380, 0.0, 0.60),
     ("COMPRESSION", 60, 0.0, 0.35), ("BREAKOUT_UP", 460, 2.2, 1.20)),
)
for _script in DAY_SCRIPTS:
    assert sum(item[1] for item in _script) == BARS_PER_DAY


class Lcg:
    """Deterministic pseudo-random source (no dependency on the random module)."""

    def __init__(self, seed: int):
        self.state = seed & 0x7FFFFFFF

    def uniform(self) -> float:
        self.state = (1103515245 * self.state + 12345) & 0x7FFFFFFF
        return self.state / 0x7FFFFFFF


def metadata(symbol: str) -> SymbolMetadata:
    spec = SPECS[symbol]
    return SymbolMetadata(
        broker_symbol=symbol, canonical_symbol=symbol, base_currency=spec["currency"],
        quote_currency="USD", profit_currency="USD", contract_size=spec["contract"],
        tick_size=spec["tick"], tick_value=spec["tick"] * spec["contract"],
        digits=spec["digits"], volume_min=D("0.01"), volume_max=D("50"),
        volume_step=D("0.01"), calculation_mode="FOREX", trading_status="FULL",
        source=SOURCE, effective_timestamp=datetime(2025, 1, 1, tzinfo=UTC),
        account_currency="USD", version="1",
    )


def generate_m1(symbol: str, days: int, seed: int) -> List[MarketCandle]:
    spec = SPECS[symbol]
    vol = spec["vol"]
    tick = spec["tick"]
    rng = Lcg(seed)
    price = spec["base"]
    candles: List[MarketCandle] = []
    total = days * BARS_PER_DAY
    labels: List[Tuple[str, float, float]] = []
    for day in range(days):
        for label, bars, drift_scale, vol_scale in DAY_SCRIPTS[day % len(DAY_SCRIPTS)]:
            labels.extend([(label, drift_scale, vol_scale)] * bars)
    mid = price
    for step in range(total):
        label, drift_scale, vol_scale = labels[step]
        if step == 0 or labels[step - 1][0] != label:
            mid = price
        shock = (D(str(rng.uniform())) - D("0.5")) * D("2") * vol * D(str(vol_scale))
        drift = D("0")
        if label == "RANGE":
            drift = (mid - price) * D("0.12")
        elif drift_scale:
            drift = vol * D(str(abs(drift_scale))) * D("0.45") * (1 if drift_scale > 0 else -1)
        open_ = price
        close = max(tick, open_ + drift + shock)
        wick = vol * D("0.7") * D(str(max(0.2, rng.uniform())))
        high = max(open_, close) + wick
        low = max(tick, min(open_, close) - wick)
        volume = D(str(int(80 + 160 * rng.uniform())))
        if abs(close - open_) > vol * D("2"):
            volume *= D("2.5")
        # Each session occupies the first 12 hours of its own calendar day, so a
        # synthetic "trading day" is a real date and sessions never overlap.
        ts = START + timedelta(days=step // BARS_PER_DAY, minutes=step % BARS_PER_DAY)
        candles.append(MarketCandle(
            symbol=symbol, timeframe="M1",
            open=open_.quantize(tick), high=high.quantize(tick),
            low=low.quantize(tick), close=close.quantize(tick),
            start_time=ts, end_time=ts + timedelta(minutes=1), source=SOURCE,
            status=CandleStatus.COMPLETE, volume=volume, price_basis="MID",
            source_provenance=(SOURCE,),
        ))
        price = close
    return candles


def aggregate_m5(symbol: str, m1: Sequence[MarketCandle]) -> List[MarketCandle]:
    """Aggregate completed M1 candles into completed M5 candles, never across the
    overnight gap between synthetic sessions."""
    out: List[MarketCandle] = []
    buckets: Dict[Tuple[int, int], List[MarketCandle]] = {}
    for item in m1:
        key = (item.start_time.toordinal(), (item.start_time.hour * 60
                                             + item.start_time.minute) // 5)
        buckets.setdefault(key, []).append(item)
    for key in sorted(buckets):
        group = buckets[key]
        if len(group) != 5:
            continue
        out.append(MarketCandle(
            symbol=symbol, timeframe="M5", open=group[0].open,
            high=max(item.high for item in group), low=min(item.low for item in group),
            close=group[-1].close, start_time=group[0].start_time,
            end_time=group[-1].end_time, source=SOURCE, status=CandleStatus.COMPLETE,
            volume=sum((item.volume or D("0") for item in group), D("0")),
            price_basis="MID", source_provenance=(SOURCE,),
        ))
    return out


def snapshot_for(symbol: str, m1_candle: MarketCandle, m5_candle: MarketCandle,
                 timepoint: datetime) -> MarketSnapshot:
    spec = SPECS[symbol]
    meta = metadata(symbol)
    spread = spec["spread"]
    bid = m1_candle.close
    ask = bid + spread
    tick = MarketTick(symbol, bid, ask, timepoint, SOURCE, None, timepoint, meta.version)
    ticks = spread / meta.tick_size
    state = ("SPREAD_REJECTED" if ticks >= D("100")
             else "SPREAD_WARNING" if ticks >= D("10") else "SPREAD_NORMAL")
    return MarketSnapshot(
        symbol=symbol, tick=tick, m1=m1_candle, m5=m5_candle, metadata=meta,
        quality=DataQuality(symbol, QualityState.HEALTHY, (), ()), source=SOURCE,
        snapshot_timestamp=timepoint, last_successful_update=timepoint, rejections=(),
        gaps=(), spread=SpreadMetrics(spread, ticks, spread / meta.tick_size, state,
                                      meta.quote_currency),
        mode=MarketMode.REPLAY, source_provenance=(SOURCE,), metadata_version=meta.version,
        observation_metadata_version=meta.version, require_m5=True,
        # A completed M5 may be up to five minutes old while M1 keeps scanning.
        candle_stale_seconds=300,
    )


def day_slices(candles: Sequence[MarketCandle]) -> Dict[int, List[MarketCandle]]:
    grouped: Dict[int, List[MarketCandle]] = {}
    for item in candles:
        grouped.setdefault(item.start_time.toordinal(), []).append(item)
    return {key: grouped[key] for key in sorted(grouped)}


def run(days: int) -> dict:
    engine = StrategyEngine(StrategyConfig(profiles=dict(DEFAULT_PROFILES)))
    scans = []
    outcomes = []
    latencies: List[float] = []
    generated: Dict[str, Tuple[List[MarketCandle], List[MarketCandle]]] = {}
    for offset, symbol in enumerate(sorted(SPECS)):
        m1 = generate_m1(symbol, days, seed=1000 + offset)
        generated[symbol] = (m1, aggregate_m5(symbol, m1))

    for symbol, (m1, m5) in generated.items():
        # Evaluate inside one continuous session at a time: the overnight gap
        # between synthetic sessions must never be treated as a single bar.
        sessions = day_slices(m1)
        m5_by_day = day_slices(m5)
        for day, session in sessions.items():
            day_m5 = m5_by_day[day]
            for index in range(WARMUP_M1, len(session)):
                timepoint = session[index].end_time
                completed_m5 = sum(1 for candle in day_m5 if candle.end_time <= timepoint)
                if completed_m5 < WARMUP_M5:
                    continue
                snapshot = snapshot_for(symbol, session[index], day_m5[completed_m5 - 1],
                                        timepoint)
                m1_window = MarketSeries(
                    symbol, "M1", tuple(session[index - WARMUP_M1 + 1:index + 1]), timepoint)
                m5_window = MarketSeries(
                    symbol, "M5", tuple(day_m5[completed_m5 - WARMUP_M5:completed_m5]), timepoint)
                started = time.perf_counter()
                # One canonical construction per scan through the public entry
                # point; the engine validates anchors and rebuilds indicators.
                result = engine.evaluate_symbol(snapshot, m1_window, m5_window)
                latencies.append((time.perf_counter() - started) * 1000)
                scans.append(result)
                for candidate in result.selected:
                    signal = build_signal(candidate)
                    forward = tuple(session[index + 1:index + 1 + HORIZON_BARS])
                    if not forward:
                        continue
                    # Midpoint base model: half the spread on entry plus half on
                    # exit = one full spread per round trip (STRAT-04).
                    cost_r = SPECS[symbol]["spread"] / candidate.risk_distance
                    outcomes.append(track_outcome(signal, forward, cost_r=cost_r,
                                                  horizon=HORIZON_BARS))

    frequency = candidate_frequency(scans)
    report = build_report(outcomes, scans, evidence_label="SYNTHETIC")
    payload = {
        "label": "SYNTHETIC",
        "generated_at": datetime.now(UTC).isoformat(),
        "limitations": [
            "Synthetic price path, not broker history.",
            "No commission, swap or slippage data: only the bid/ask spread is "
            "charged, half on entry and half on exit (one full spread round trip).",
            "Tick volume proxy only; no exchange traded volume.",
            "Trades are tracked for 60 forward M1 candles; unresolved trades are reported.",
            "The high synthetic win rate is an artefact of a generator that trends "
            "cleanly after breakouts. It is not evidence of edge and must not be "
            "quoted as performance.",
        ],
        "config": {
            "days": days,
            "symbols": sorted(SPECS),
            "bars_per_day": BARS_PER_DAY,
            "scans": len(scans),
            "strategy_version": engine.config.strategy_version,
            "config_version": engine.config.config_version,
            "scoring_version": engine.config.scoring_version,
        },
        "candidate_frequency": {
            "trading_days": frequency.trading_days,
            "discovered": frequency.total_discovered,
            "qualified": frequency.total_qualified,
            "selected": frequency.total_selected,
            "average_discovered_per_day": str(frequency.average_discovered_per_day),
            "average_qualified_per_day": str(frequency.average_qualified_per_day),
            "median_qualified_per_day": str(frequency.median_qualified_per_day),
            "min_qualified_per_day": frequency.minimum_qualified_per_day,
            "max_qualified_per_day": frequency.maximum_qualified_per_day,
            "zero_qualified_days": frequency.zero_qualified_days,
            "zero_qualified_share": str(frequency.zero_qualified_share),
            "by_symbol": dict(frequency.by_symbol),
            "by_strategy": dict(frequency.by_strategy),
            "by_regime": dict(frequency.by_regime),
            "by_grade": dict(frequency.by_grade),
        },
        "rejection_breakdown": rejection_breakdown(scans),
        "spread_cost_model": {
            "base": "half observed spread on entry + half on exit = one full spread round trip",
            "stress_multipliers": ["2x", "3x (stress only, not base cost)"],
            "commission": "UNAVAILABLE",
            "swap": "UNAVAILABLE",
            "slippage": "UNAVAILABLE",
        },
        "performance": report,
        "latency_ms": {
            "scans": len(latencies),
            "mean": round(statistics.fmean(latencies), 3) if latencies else None,
            "median": round(statistics.median(latencies), 3) if latencies else None,
            "p95": round(sorted(latencies)[int(len(latencies) * 0.95) - 1], 3) if latencies else None,
            "max": round(max(latencies), 3) if latencies else None,
        },
    }
    return payload


def markdown(payload: dict) -> str:
    frequency = payload["candidate_frequency"]
    performance = payload["performance"]
    overall = performance.get("performance") or {}
    latency = payload["latency_ms"]
    lines = [
        "# APEX-1M Strategy Engine — Synthetic Candidate & Performance Report",
        "",
        "> **LABEL: SYNTHETIC.** These numbers come from a deterministic generated "
        "price path. They are not broker history and must not be read as profitability.",
        "",
        "## Scope",
        "",
        f"- Trading days: {frequency['trading_days']}",
        f"- Instruments: {', '.join(payload['config']['symbols'])}",
        f"- Scans: {payload['config']['scans']}",
        f"- Strategy/config/scoring versions: {payload['config']['strategy_version']} / "
        f"{payload['config']['config_version']} / {payload['config']['scoring_version']}",
        "",
        "## Candidate frequency",
        "",
        "| Metric | Value |",
        "|---|---:|",
        f"| Discovered candidates | {frequency['discovered']} |",
        f"| Qualified (A/B) candidates | {frequency['qualified']} |",
        f"| Selected candidates | {frequency['selected']} |",
        f"| Average qualified / day | {frequency['average_qualified_per_day']} |",
        f"| Median qualified / day | {frequency['median_qualified_per_day']} |",
        f"| Min / max qualified per day | {frequency['min_qualified_per_day']} / "
        f"{frequency['max_qualified_per_day']} |",
        f"| Days with zero qualified candidates | {frequency['zero_qualified_days']} "
        f"({frequency['zero_qualified_share']}) |",
        "",
        "### By symbol",
        "",
        "| Symbol | Candidates |",
        "|---|---:|",
    ]
    for key, value in sorted(frequency["by_symbol"].items()):
        lines.append(f"| {key} | {value} |")
    lines += ["", "### By strategy", "", "| Strategy | Candidates |", "|---|---:|"]
    for key, value in sorted(frequency["by_strategy"].items()):
        lines.append(f"| {key} | {value} |")
    lines += ["", "### By regime", "", "| Regime | Candidates |", "|---|---:|"]
    for key, value in sorted(frequency["by_regime"].items()):
        lines.append(f"| {key} | {value} |")
    lines += ["", "### By grade", "", "| Grade | Candidates |", "|---|---:|"]
    for key, value in sorted(frequency["by_grade"].items()):
        lines.append(f"| {key} | {value} |")
    lines += ["", "## Daily target analysis (3-4 candidates/day)", ""]
    average = Decimal(frequency["average_qualified_per_day"])
    verdict = ("the synthetic sample reaches the 3-4/day research band"
               if average >= 3 else
               "the synthetic sample stays below the 3-4/day research band")
    lines.append(f"Average qualified candidates per day is **{average}**, so {verdict} "
                 "across all three instruments. This is a property of synthetic data and "
                 "cannot be used to claim the target is achievable on real history. The "
                 "engine never lowers a threshold to reach the band.")
    lines += ["", "## Performance (R units, midpoint half-spread on entry and exit)", ""]
    lines += ["| Metric | Value |", "|---|---:|"]
    for key in ("trades", "resolved", "unresolved", "wins", "losses", "win_rate",
                "average_win_r", "average_loss_r", "expectancy_r", "profit_factor",
                "max_drawdown_r", "max_consecutive_losses"):
        if key in overall:
            lines.append(f"| {key} | {overall[key]} |")
    lines += ["", "### Cost sensitivity", "", "| Cost multiplier | Expectancy R | Trades |",
              "|---|---:|---:|"]
    for multiplier, expectancy in sorted((performance.get("cost_sensitivity") or {}).items()):
        lines.append(f"| {multiplier}x | {expectancy} | {overall.get('trades')} |")
    lines += ["", "## Rejection diagnostics (top reasons)", "", "| Reason | Count |", "|---|---:|"]
    for key, value in sorted(payload["rejection_breakdown"].items(),
                             key=lambda item: -item[1])[:15]:
        lines.append(f"| {key} | {value} |")
    lines += ["", "## Processing latency", "",
              f"- Mean: {latency['mean']} ms per scan",
              f"- Median: {latency['median']} ms",
              f"- p95: {latency['p95']} ms",
              f"- Max: {latency['max']} ms", "",
              "## Limitations", ""]
    lines += [f"- {item}" for item in payload["limitations"]]
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=20)
    parser.add_argument("--out", default="reports")
    args = parser.parse_args()
    started = time.perf_counter()
    payload = run(args.days)
    target = Path(__file__).resolve().parents[1] / args.out
    target.mkdir(parents=True, exist_ok=True)
    (target / "strategy_synthetic_replay.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    (target / "STRATEGY_EVALUATION_REPORT.md").write_text(markdown(payload), encoding="utf-8")
    print(f"scans={payload['config']['scans']} outcomes="
          f"{payload['performance'].get('performance', {}).get('trades')} "
          f"qualified={payload['candidate_frequency']['qualified']} "
          f"in {time.perf_counter() - started:.1f}s")
    print(json.dumps(payload["candidate_frequency"], indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
