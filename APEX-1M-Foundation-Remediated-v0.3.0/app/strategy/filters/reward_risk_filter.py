"""Minimum net-aware reward/risk of 1:2.

Gross reward minus estimated exit cost, over risk distance plus estimated entry
cost. Costs that are unavailable are reported as unknown, not assumed free.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Optional, Tuple

from ..config import SymbolProfile
from ..costs import CostEstimate, estimate_cost, net_reward_risk
from ..enums import EvidenceOutcome, RejectionReason, Requirement
from ..models import Candidate, Evidence, StrategyContext
from .base import FilterOutcome, merge


def evaluate_reward_risk(ctx: StrategyContext, candidate: Candidate,
                         profile: SymbolProfile) -> Tuple[FilterOutcome, Optional[Decimal], CostEstimate]:
    cost = estimate_cost(ctx)
    gross = candidate.reward_distance
    net = net_reward_risk(gross, candidate.risk_distance, cost)
    limit = profile.min_reward_risk
    evidence = [
        Evidence("GROSS_REWARD_RISK", Requirement.INFORMATIONAL, EvidenceOutcome.PASSED,
                 f"{candidate.reward_risk_ratio}"),
        Evidence("NET_REWARD_RISK", Requirement.MANDATORY,
                 EvidenceOutcome.PASSED if net is not None and net >= limit
                 else EvidenceOutcome.FAILED,
                 f"net={net}, minimum={limit}, cost_source={cost.source}"),
    ]
    if net is None:
        evidence.append(Evidence("NET_RR_REJECT", Requirement.MANDATORY,
                                 EvidenceOutcome.FAILED,
                                 "costs exceeded the reward"))
        return FilterOutcome(False, tuple(evidence), (RejectionReason.RR_BELOW_MINIMUM,)), net, cost
    if net < limit:
        return FilterOutcome(False, tuple(evidence),
                             (RejectionReason.RR_BELOW_MINIMUM,)), net, cost
    return FilterOutcome(True, tuple(evidence), ()), net, cost
