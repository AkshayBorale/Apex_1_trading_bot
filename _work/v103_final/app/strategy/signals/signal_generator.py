"""Build the final immutable proposal from a *selected* candidate.

No candidate becomes a signal unless the scanner selected it under the
portfolio constraint, and nothing here approves or executes anything: the risk
engine remains the sole approval authority.

STRAT-05: a signal may only claim healthy source quality when its candidate was
produced from a validated, strategy-eligible snapshot.  The quality label is
copied from the candidate, never hard-coded.
"""
from __future__ import annotations

from ..enums import CandidateStatus
from ..models import Candidate, StrategySignal, make_signal_id


def build_signal(candidate: Candidate) -> StrategySignal:
    if not isinstance(candidate, Candidate):
        raise ValueError("Candidate required")
    if candidate.status is not CandidateStatus.SELECTED:
        raise ValueError("only a SELECTED candidate may become a signal")
    if candidate.quality_grade.value not in ("A", "B"):
        raise ValueError("only A or B graded candidates may become signals")
    if candidate.source_snapshot_quality != "HEALTHY" or not candidate.source_snapshot_eligible:
        raise ValueError("signal requires a validated strategy-eligible HEALTHY snapshot")
    if candidate.source_snapshot_timestamp is None:
        raise ValueError("signal requires the source snapshot timestamp")
    reasons = tuple(
        item.code for item in candidate.evidence
        if item.outcome.value == "PASSED" and item.requirement.value in ("MANDATORY", "OPTIONAL")
    )
    return StrategySignal(
        signal_id=make_signal_id(candidate),
        strategy_version=candidate.strategy_version,
        config_version=candidate.config_version,
        scoring_version=candidate.scoring_version,
        symbol=candidate.symbol,
        strategy_type=candidate.strategy,
        direction=candidate.direction,
        regime=candidate.regime,
        evaluation_time=candidate.evaluation_time,
        source_snapshot_timestamp=candidate.source_snapshot_timestamp,
        source_snapshot_quality=candidate.source_snapshot_quality,
        metadata_version=candidate.metadata_version,
        entry_reference=candidate.entry_reference,
        stop_loss=candidate.stop_loss,
        take_profit=candidate.take_profit,
        risk_distance=candidate.risk_distance,
        reward_distance=candidate.reward_distance,
        reward_risk_ratio=candidate.reward_risk_ratio,
        quality_score=candidate.quality_score,
        quality_grade=candidate.quality_grade,
        confirmation_reasons=reasons,
        rejection_reasons=candidate.rejection_reasons,
        status=CandidateStatus.SELECTED,
        candidate_id=candidate.candidate_id,
    )
