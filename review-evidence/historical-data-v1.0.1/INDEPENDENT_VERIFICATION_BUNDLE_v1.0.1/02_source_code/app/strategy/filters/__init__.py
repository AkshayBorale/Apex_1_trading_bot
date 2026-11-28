"""Global hard-validation layer shared by every strategy and candidate."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional, Tuple

from ..config import StrategyConfig, SymbolProfile
from ..costs import CostEstimate, estimate_cost
from ..enums import RejectionReason
from ..models import Candidate, Evidence, StrategyContext
from .base import FilterOutcome, fail, merge, ok
from .candle_filter import check_candles
from .data_quality import check_market_data
from .reward_risk_filter import evaluate_reward_risk
from .spread_filter import check_snapshot_spread_state, check_spread
from .structural_filter import check_structure
from .volatility_filter import check_volatility


@dataclass(frozen=True)
class GlobalValidation:
    passed: bool
    evidence: Tuple[Evidence, ...]
    reasons: Tuple[RejectionReason, ...]
    net_reward_risk: Optional[Decimal]
    cost: CostEstimate

    def __post_init__(self):
        object.__setattr__(self, "evidence", tuple(self.evidence))
        object.__setattr__(self, "reasons", tuple(dict.fromkeys(self.reasons)))


def apply_global_filters(ctx: StrategyContext, candidate: Candidate,
                         profile: SymbolProfile,
                         config: StrategyConfig) -> GlobalValidation:
    """Every candidate must clear the identical hard layer. No score can bypass it."""
    outcomes = [
        check_market_data(ctx, config),
        check_candles(ctx),
        check_snapshot_spread_state(ctx),
        check_spread(ctx, profile, candidate.risk_distance),
        check_volatility(ctx, profile, candidate.risk_distance),
        check_structure(ctx, candidate, profile),
    ]
    merged = merge(outcomes)
    if not merged.passed:
        cost = estimate_cost(ctx)
        return GlobalValidation(False, merged.evidence, merged.reasons, None, cost)
    rr_outcome, net_rr, cost = evaluate_reward_risk(ctx, candidate, profile)
    combined = merge([merged, rr_outcome])
    return GlobalValidation(combined.passed, combined.evidence, combined.reasons, net_rr, cost)


__all__ = [
    "GlobalValidation", "apply_global_filters", "check_candles", "check_market_data",
    "check_spread", "check_structure", "check_volatility", "evaluate_reward_risk",
    "fail", "merge", "ok",
]
