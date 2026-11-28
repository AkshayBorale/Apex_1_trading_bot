"""Aggregation of candidate frequency and outcomes for review reports.

Scopes that must never be conflated are kept separate: synthetic scenarios,
historical replay and out-of-sample results each carry their own label supplied
by the caller.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from ..enums import CandidateStatus, OutcomeResult, QualityGrade
from ..models import Candidate, ScanResult
from ..numeric import ZERO, median, safe_div
from .outcome_tracker import TradeOutcome
from .performance_metrics import PerformanceSummary, cost_sensitivity, summarize


@dataclass(frozen=True)
class CandidateFrequency:
    trading_days: int
    total_discovered: int
    total_qualified: int
    total_selected: int
    average_discovered_per_day: Decimal
    average_qualified_per_day: Decimal
    median_qualified_per_day: Decimal
    minimum_qualified_per_day: int
    maximum_qualified_per_day: int
    zero_qualified_days: int
    zero_qualified_share: Decimal
    by_symbol: Dict[str, int]
    by_strategy: Dict[str, int]
    by_regime: Dict[str, int]
    by_grade: Dict[str, int]


def candidate_frequency(scans: Sequence[ScanResult]) -> CandidateFrequency:
    per_day_discovered: Dict[date, int] = defaultdict(int)
    per_day_qualified: Dict[date, int] = defaultdict(int)
    per_day_selected: Dict[date, int] = defaultdict(int)
    by_symbol: Counter = Counter()
    by_strategy: Counter = Counter()
    by_regime: Counter = Counter()
    by_grade: Counter = Counter()
    total_discovered = 0
    for scan in scans:
        day = scan.evaluation_time.date()
        unique = {}
        for candidate in scan.candidates:
            unique.setdefault(candidate.candidate_id, candidate)
        discovered = len(unique)
        qualified = len({item.candidate_id for item in scan.qualified})
        selected = len(scan.selected)
        per_day_discovered[day] += discovered
        per_day_qualified[day] += qualified
        per_day_selected[day] += selected
        total_discovered += discovered
        for candidate in unique.values():
            by_symbol[candidate.symbol] += 1
            by_strategy[candidate.strategy.value] += 1
            by_regime[candidate.regime.value] += 1
            by_grade[candidate.quality_grade.value] += 1
    days = sorted(set(per_day_discovered) | set(per_day_qualified))
    if not days:
        return CandidateFrequency(0, 0, 0, 0, ZERO, ZERO, ZERO, 0, 0, 0, ZERO, {}, {}, {}, {})
    qualified_counts = [per_day_qualified[day] for day in days]
    zero_days = sum(1 for value in qualified_counts if value == 0)
    return CandidateFrequency(
        trading_days=len(days),
        total_discovered=total_discovered,
        total_qualified=sum(qualified_counts),
        total_selected=sum(per_day_selected.values()),
        average_discovered_per_day=safe_div(Decimal(total_discovered), Decimal(len(days)), ZERO),
        average_qualified_per_day=safe_div(Decimal(sum(qualified_counts)), Decimal(len(days)), ZERO),
        median_qualified_per_day=median([Decimal(value) for value in qualified_counts]) or ZERO,
        minimum_qualified_per_day=min(qualified_counts),
        maximum_qualified_per_day=max(qualified_counts),
        zero_qualified_days=zero_days,
        zero_qualified_share=safe_div(Decimal(zero_days), Decimal(len(days)), ZERO),
        by_symbol=dict(sorted(by_symbol.items())),
        by_strategy=dict(sorted(by_strategy.items())),
        by_regime=dict(sorted(by_regime.items())),
        by_grade=dict(sorted(by_grade.items())),
    )


def _group(outcomes: Iterable[TradeOutcome], attribute: str) -> Dict[str, PerformanceSummary]:
    buckets: Dict[str, List[TradeOutcome]] = defaultdict(list)
    for outcome in outcomes:
        buckets[str(getattr(outcome, attribute))].append(outcome)
    return {key: summarize(value) for key, value in sorted(buckets.items())}


def _summary_dict(summary: PerformanceSummary) -> Dict:
    return {
        "trades": summary.trades,
        "resolved": summary.resolved,
        "unresolved": summary.unresolved,
        "wins": summary.wins,
        "losses": summary.losses,
        "win_rate": str(summary.win_rate) if summary.win_rate is not None else None,
        "average_win_r": str(summary.average_win_r) if summary.average_win_r is not None else None,
        "average_loss_r": str(summary.average_loss_r) if summary.average_loss_r is not None else None,
        "expectancy_r": str(summary.expectancy_r) if summary.expectancy_r is not None else None,
        "profit_factor": str(summary.profit_factor) if summary.profit_factor is not None else None,
        "max_drawdown_r": str(summary.max_drawdown_r),
        "average_reward_risk": (str(summary.average_reward_risk)
                                if summary.average_reward_risk is not None else None),
        "max_mae_r": str(summary.max_mae_r),
        "max_mfe_r": str(summary.max_mfe_r),
        "max_consecutive_losses": summary.max_consecutive_losses,
    }


def build_report(outcomes: Sequence[TradeOutcome], scans: Sequence[ScanResult],
                 evidence_label: str = "SYNTHETIC") -> Dict:
    """Full statistical report. ``evidence_label`` must state the evidence class."""
    frequency = candidate_frequency(scans)
    overall = summarize(outcomes)
    return {
        "evidence_label": evidence_label,
        "candidate_frequency": {
            "trading_days": frequency.trading_days,
            "total_discovered": frequency.total_discovered,
            "total_qualified": frequency.total_qualified,
            "total_selected": frequency.total_selected,
            "average_discovered_per_day": str(frequency.average_discovered_per_day),
            "average_qualified_per_day": str(frequency.average_qualified_per_day),
            "median_qualified_per_day": str(frequency.median_qualified_per_day),
            "minimum_qualified_per_day": frequency.minimum_qualified_per_day,
            "maximum_qualified_per_day": frequency.maximum_qualified_per_day,
            "zero_qualified_days": frequency.zero_qualified_days,
            "zero_qualified_share": str(frequency.zero_qualified_share),
            "by_symbol": frequency.by_symbol,
            "by_strategy": frequency.by_strategy,
            "by_regime": frequency.by_regime,
            "by_grade": frequency.by_grade,
        },
        "performance": _summary_dict(overall),
        "by_strategy": {key: _summary_dict(value) for key, value in _group(outcomes, "strategy").items()},
        "by_symbol": {key: _summary_dict(value) for key, value in _group(outcomes, "symbol").items()},
        "by_regime": {key: _summary_dict(value) for key, value in _group(outcomes, "regime").items()},
        "by_session": {key: _summary_dict(value) for key, value in _group(outcomes, "session").items()},
        "by_result": dict(sorted(Counter(item.result.value for item in outcomes).items())),
        "cost_sensitivity": {key: (str(value) if value is not None else None)
                             for key, value in cost_sensitivity(outcomes).items()},
        "cost_model": {
            "spread_base": ("midpoint pricing: half the observed spread on entry plus "
                            "half on exit = one full spread per round trip"),
            "spread_stress": ("cost_sensitivity multipliers 2x and 3x are stress "
                              "scenarios, not the base round-trip cost"),
            "commission": "UNAVAILABLE offline; not invented",
            "swap": "UNAVAILABLE offline; not invented",
            "slippage": "UNAVAILABLE offline; not invented",
        },
        "chronology": ("resolved outcomes sorted by (resolved_at, signal_id); "
                       "unresolved outcomes excluded from equity and streak statistics"),
    }


def rejection_breakdown(scans: Sequence[ScanResult]) -> Dict[str, int]:
    counter: Counter = Counter()
    for scan in scans:
        for reason in scan.no_trade_reasons:
            counter[reason.value] += 1
        for candidate in scan.candidates:
            for reason in candidate.rejection_reasons:
                counter[reason.value] += 1
    return dict(sorted(counter.items()))


__all__ = [
    "CandidateFrequency", "build_report", "candidate_frequency", "rejection_breakdown",
]
