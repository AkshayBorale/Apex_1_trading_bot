"""Reporting for simulated trades, with explicit cost tiers and limitations."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from ..market_data.clock import require_utc
from .enums import CostTier
from .models import SimulatedTrade, SimulationResult

ZERO = Decimal("0")


def _ordered(result: SimulationResult) -> List[SimulatedTrade]:
    resolved = [item for item in result.trades if item.resolved]
    return sorted(resolved, key=lambda item: (require_utc(item.exit_time), item.signal_id))


def _drawdown(values: Sequence[Decimal]) -> Decimal:
    peak = ZERO
    equity = ZERO
    worst = ZERO
    for value in values:
        equity += value
        if equity > peak:
            peak = equity
        if peak - equity > worst:
            worst = peak - equity
    return worst


def _streak(values: Sequence[Decimal]) -> int:
    worst = current = 0
    for value in values:
        if value < 0:
            current += 1
            worst = max(worst, current)
        else:
            current = 0
    return worst


def _group(trades: Sequence[SimulatedTrade], key) -> Dict[str, Dict[str, object]]:
    groups: Dict[str, List[SimulatedTrade]] = {}
    for trade in trades:
        groups.setdefault(str(key(trade)), []).append(trade)
    output: Dict[str, Dict[str, object]] = {}
    for name in sorted(groups):
        items = groups[name]
        values = [item.net_r for item in items]
        wins = [value for value in values if value > 0]
        losses = [value for value in values if value < 0]
        output[name] = {
            "trades": len(items),
            "wins": len(wins),
            "losses": len(losses),
            "net_r": str(sum(values, ZERO)),
            "expectancy_r": str(sum(values, ZERO) / Decimal(len(items))) if items else None,
            "net_pnl": str(sum((item.net_pnl for item in items), ZERO)),
        }
    return output


def summarize(result: SimulationResult, label: str = "SYNTHETIC / HYPOTHETICAL") -> Dict[str, object]:
    if not isinstance(result, SimulationResult):
        raise ValueError("SimulationResult required")
    resolved = _ordered(result)
    unresolved = list(result.unresolved_trades)
    values = [item.spread_adjusted_r for item in resolved]
    net_values = [item.net_r for item in resolved]
    gross_values = [item.gross_r for item in resolved]
    wins = [value for value in net_values if value > 0]
    losses = [value for value in net_values if value < 0]
    gross_positive = sum((item.gross_r for item in resolved if item.gross_r > 0), ZERO)
    gross_negative = abs(sum((item.gross_r for item in resolved if item.gross_r < 0), ZERO))
    spread_positive = sum((item.spread_adjusted_r for item in resolved
                           if item.spread_adjusted_r > 0), ZERO)
    spread_negative = abs(sum((item.spread_adjusted_r for item in resolved
                               if item.spread_adjusted_r < 0), ZERO))
    fully_available = bool(resolved) and all(item.fully_adjusted_pnl is not None
                                             for item in resolved)
    fully_net: Optional[Decimal] = None
    fully_values: Optional[List[Decimal]] = None
    if fully_available:
        fully_net = sum((item.fully_adjusted_pnl for item in resolved), ZERO)
        fully_values = [item.fully_adjusted_r for item in resolved
                        if item.fully_adjusted_r is not None]
    rejections: Dict[str, int] = {}
    for item in result.rejections:
        rejections[item.reason.value] = rejections.get(item.reason.value, 0) + 1

    def _summary(values_: Sequence[Decimal]) -> Dict[str, Optional[str]]:
        if not values_:
            return {"expectancy_r": None, "profit_factor": None,
                    "average_win_r": None, "average_loss_r": None}
        pos = [value for value in values_ if value > 0]
        neg = [value for value in values_ if value < 0]
        total = sum(values_, ZERO)
        return {
            "expectancy_r": str(total / Decimal(len(values_))),
            "profit_factor": (str(sum(pos, ZERO) / abs(sum(neg, ZERO)))
                              if neg and sum(neg, ZERO) != 0 else None),
            "average_win_r": str(sum(pos, ZERO) / Decimal(len(pos))) if pos else None,
            "average_loss_r": str(sum(neg, ZERO) / Decimal(len(neg))) if neg else None,
        }

    cost_sensitivity = {}
    for multiplier in (Decimal("1"), Decimal("2"), Decimal("3")):
        scaled = [
            (item.gross_pnl - (item.spread_cost / result.cost_schedule.spread_multiplier)
             * multiplier) / item.risk_amount
            for item in resolved
        ]
        cost_sensitivity[str(multiplier)] = (
            str(sum(scaled, ZERO) / Decimal(len(scaled))) if scaled else None)

    return {
        "label": label,
        "signals_received": result.signals_received,
        "rejected": len(result.rejections),
        "rejection_reasons": dict(sorted(rejections.items())),
        "entries": len(result.trades),
        "resolved": len(resolved),
        "unresolved": len(unresolved),
        "wins": len(wins),
        "losses": len(losses),
        "breakeven": len(values) - len(wins) - len(losses),
        "win_rate": (str(Decimal(len(wins)) / Decimal(len(resolved)))
                     if resolved else None),
        "gross": {
            "net_pnl": str(sum((item.gross_pnl for item in resolved), ZERO)),
            "expectancy_r": _summary(gross_values)["expectancy_r"],
            "profit_factor": (str(gross_positive / gross_negative)
                              if gross_negative > 0 else None),
        },
        "spread_adjusted": {
            "net_pnl": str(sum((item.spread_adjusted_pnl for item in resolved), ZERO)),
            "expectancy_r": _summary(values)["expectancy_r"],
            "profit_factor": (str(spread_positive / spread_negative)
                              if spread_negative > 0 else None),
            "average_win_r": _summary(values)["average_win_r"],
            "average_loss_r": _summary(values)["average_loss_r"],
        },
        "fully_adjusted": {
            "available": fully_available,
            "net_pnl": str(fully_net) if fully_net is not None else None,
            "expectancy_r": (_summary(fully_values)["expectancy_r"]
                             if fully_values is not None else None),
        },
        "initial_equity": str(result.initial_equity),
        "final_equity": str(result.final_equity),
        "equity_basis": (CostTier.FULLY_ADJUSTED.value if fully_available
                         else CostTier.SPREAD_ADJUSTED.value),
        "max_drawdown_r": str(_drawdown(net_values)),
        "max_consecutive_losses": _streak(net_values),
        "average_reward_risk": (str(sum(
            ((item.take_profit - item.entry_price if item.direction.value == "BUY"
              else item.entry_price - item.take_profit) / abs(item.entry_price - item.stop_loss))
            for item in resolved) / Decimal(len(resolved))) if resolved else None),
        "trades": [
            {
                "trade_id": item.trade_id,
                "signal_id": item.signal_id,
                "symbol": item.symbol,
                "strategy": item.strategy,
                "regime": item.regime,
                "grade": item.grade,
                "direction": item.direction.value,
                "result": item.result.value,
                "entry_time": item.entry_time.isoformat(),
                "exit_time": item.exit_time.isoformat() if item.exit_time else None,
                "entry_price": str(item.entry_price),
                "exit_price": str(item.exit_price) if item.exit_price is not None else None,
                "volume": str(item.volume),
                "gross_r": str(item.gross_r),
                "spread_adjusted_r": str(item.spread_adjusted_r),
                "fully_adjusted_r": (str(item.fully_adjusted_r)
                                     if item.fully_adjusted_r is not None else None),
                "unrealised_r": (str(item.unrealised_r)
                                 if item.unrealised_r is not None else None),
                "bars_held": item.bars_held,
                "approximate": item.approximate,
                "approval_origin": item.approval_origin,
                "entry_spread": (str(item.entry_spread)
                                 if item.entry_spread is not None else None),
                "exit_spread": (str(item.exit_spread)
                                if item.exit_spread is not None else None),
                "resolved": item.resolved,
                "last_price": (str(item.last_price)
                               if item.last_price is not None else None),
                "unrealised_pnl": (str(item.unrealised_pnl)
                                   if item.unrealised_pnl is not None else None),
                "gap": item.gap.to_dict() if item.gap is not None else None,
            }
            for item in sorted(result.trades,
                               key=lambda trade: (trade.entry_time, trade.signal_id))
        ],
        "by_symbol": _group(resolved, lambda item: item.symbol),
        "by_strategy": _group(resolved, lambda item: item.strategy),
        "by_regime": _group(resolved, lambda item: item.regime),
        "by_grade": _group(resolved, lambda item: item.grade),
        "cost_sensitivity": cost_sensitivity,
        "cost_status": result.cost_schedule.status,
        "approximate_mid_only_trades": sum(1 for item in result.trades if item.approximate),
        "approval_origins": {
            origin: sum(1 for item in result.trades if item.approval_origin == origin)
            for origin in sorted({item.approval_origin for item in result.trades})
        },
        "fully_adjusted_limitation": (
            "UNAVAILABLE: gross and spread-adjusted only; commission, swap and "
            "slippage must all be supplied before fully cost-adjusted results exist"
            if not fully_available else None),
        "unresolved_trades": [
            {
                "signal_id": item.signal_id,
                "symbol": item.symbol,
                "result": item.result.value,
                "classification": (item.gap.classification.value
                                   if item.gap is not None else None),
                "reason": item.gap.reason if item.gap is not None else None,
                "last_valid_candle_timestamp": (
                    item.gap.last_valid_candle_timestamp.isoformat()
                    if item.gap is not None
                    and item.gap.last_valid_candle_timestamp is not None
                    else None),
                "expected_next_timestamp": (
                    item.gap.expected_next_timestamp.isoformat()
                    if item.gap is not None
                    and item.gap.expected_next_timestamp is not None
                    else None),
                "first_post_gap_timestamp": (
                    item.gap.first_post_gap_timestamp.isoformat()
                    if item.gap is not None
                    and item.gap.first_post_gap_timestamp is not None
                    else None),
                "missing_candle_count": (item.gap.missing_candle_count
                                         if item.gap is not None else None),
                "gap_duration_seconds": (
                    int(item.gap.gap_duration.total_seconds())
                    if item.gap is not None
                    and item.gap.gap_duration is not None else None),
                "detected_at": (item.gap.detected_at.isoformat()
                                if item.gap is not None else None),
                "data_source": (item.gap.data_source
                                if item.gap is not None else None),
                "source_provenance": (list(item.gap.source_provenance)
                                      if item.gap is not None else []),
                "exit_time": None,
                "exit_price": None,
                "unrealised_pnl": (str(item.unrealised_pnl)
                                   if item.unrealised_pnl is not None else None),
                "unrealised_r": (str(item.unrealised_r)
                                 if item.unrealised_r is not None else None),
                "last_price": (str(item.last_price)
                               if item.last_price is not None else None),
                "gap": item.gap.to_dict() if item.gap is not None else None,
            }
            for item in unresolved
        ],
        "result_digest": result.digest(),
    }


def write_json(result: SimulationResult, path: Path, label: str = "SYNTHETIC / HYPOTHETICAL") -> Dict[str, object]:
    payload = summarize(result, label)
    Path(path).write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n",
                          encoding="utf-8")
    return payload


def render_markdown(result: SimulationResult, label: str = "SYNTHETIC / HYPOTHETICAL") -> str:
    data = summarize(result, label)
    lines = [
        "# Trade Simulation Report",
        "",
        f"**LABEL: {label}.** Simulated outcomes are not evidence of profitability,",
        "production readiness or live/demo performance.",
        "",
        f"- Result digest: `{data['result_digest']}`",
        f"- Signals received: {data['signals_received']}",
        f"- Rejected: {data['rejected']} ({data['rejection_reasons']})",
        f"- Entries: {data['entries']} · resolved: {data['resolved']} · unresolved: {data['unresolved']}",
        f"- Wins / losses / breakeven: {data['wins']} / {data['losses']} / {data['breakeven']}",
        f"- Win rate: {data['win_rate']}",
        f"- Equity: {data['initial_equity']} → {data['final_equity']} ({data['equity_basis']})",
        "",
        "## Cost tiers",
        "",
        "| Tier | Net P&L | Expectancy R | Profit factor |",
        "|---|---:|---:|---:|",
        f"| Gross | {data['gross']['net_pnl']} | {data['gross']['expectancy_r']} | {data['gross']['profit_factor']} |",
        f"| Spread-adjusted | {data['spread_adjusted']['net_pnl']} | {data['spread_adjusted']['expectancy_r']} | {data['spread_adjusted']['profit_factor']} |",
        f"| Fully adjusted | {data['fully_adjusted']['net_pnl']} | {data['fully_adjusted']['expectancy_r']} | — |",
        "",
        f"Fully adjusted available: **{data['fully_adjusted']['available']}**. "
        f"{data['fully_adjusted_limitation'] or ''}",
        "",
        "## Risk and path",
        "",
        f"- Max drawdown: {data['max_drawdown_r']} R",
        f"- Max consecutive losses: {data['max_consecutive_losses']}",
        f"- Average reward/risk: {data['average_reward_risk']}",
        f"- MID-only approximate trades: {data['approximate_mid_only_trades']}",
        "",
        "## Cost sensitivity (expectancy R)",
        "",
        "| Spread multiplier | Expectancy R |",
        "|---|---:|",
    ]
    for multiplier, value in data["cost_sensitivity"].items():
        note = " (base)" if multiplier == "1" else " (stress)"
        lines.append(f"| {multiplier}x{note} | {value} |")
    lines += ["", "## Trade R-multiples", "",
              "| Symbol | Strategy | Result | Gross R | Spread R | Fully R | Bars |",
              "|---|---|---|---:|---:|---:|---:|"]
    for item in data["trades"]:
        unresolved_trade = not item["resolved"]
        gross = "—" if unresolved_trade else item["gross_r"]
        spread = "—" if unresolved_trade else item["spread_adjusted_r"]
        fully = "—" if unresolved_trade else (item["fully_adjusted_r"] or "UNAVAILABLE")
        unrealised = (f" (unrealised {item['unrealised_r']} R)"
                      if unresolved_trade else "")
        lines.append(f"| {item['symbol']} | {item['strategy']} | {item['result']}{unrealised} | "
                     f"{gross} | {spread} | {fully} | {item['bars_held']} |")
    lines += ["", "## By symbol", "",
              "| Symbol | Trades | Wins | Losses | Net R | Expectancy R |",
              "|---|---:|---:|---:|---:|---:|"]
    for name, group in data["by_symbol"].items():
        lines.append(f"| {name} | {group['trades']} | {group['wins']} | {group['losses']} | {group['net_r']} | {group['expectancy_r']} |")
    lines += ["", "## By strategy", "",
              "| Strategy | Trades | Wins | Losses | Net R | Expectancy R |",
              "|---|---:|---:|---:|---:|---:|"]
    for name, group in data["by_strategy"].items():
        lines.append(f"| {name} | {group['trades']} | {group['wins']} | {group['losses']} | {group['net_r']} | {group['expectancy_r']} |")
    lines += ["", "## By regime", "",
              "| Regime | Trades | Wins | Losses | Net R |",
              "|---|---:|---:|---:|---:|"]
    for name, group in data["by_regime"].items():
        lines.append(f"| {name} | {group['trades']} | {group['wins']} | {group['losses']} | {group['net_r']} |")
    lines += ["", "## By grade", "",
              "| Grade | Trades | Wins | Losses | Net R |",
              "|---|---:|---:|---:|---:|"]
    for name, group in data["by_grade"].items():
        lines.append(f"| {name} | {group['trades']} | {group['wins']} | {group['losses']} | {group['net_r']} |")
    lines += ["", "## Cost availability", "",
              f"`{json.dumps(data['cost_status'], sort_keys=True)}`", ""]
    if data["unresolved_trades"]:
        lines += ["## Unresolved positions", "",
                  "Unresolved trades are excluded from win/loss, expectancy,",
                  "profit factor, drawdown, equity and streak statistics.", ""]
        for item in data["unresolved_trades"]:
            lines.append(
                f"- {item['signal_id']} {item['symbol']}: {item['result']} "
                f"[{item['classification']}] {item['reason']}")
            lines.append(
                f"  last valid candle {item['last_valid_candle_timestamp']} "
                f"at {item['last_price']} (unrealised {item['unrealised_pnl']} / "
                f"{item['unrealised_r']} R); expected next "
                f"{item['expected_next_timestamp']}; first post-gap "
                f"{item['first_post_gap_timestamp']}; missing "
                f"{item['missing_candle_count']} M1 candles")
        lines.append("")
    return "\n".join(lines)


__all__ = ["render_markdown", "summarize", "write_json"]
