"""Turn a strategy evaluation into a validated, scored candidate."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Optional, Tuple

from ..config import StrategyConfig
from ..enums import CandidateStatus, QualityGrade, RejectionReason
from ..filters import GlobalValidation, apply_global_filters
from ..models import Candidate, DecisionTrace, StrategyContext
from ..numeric import ZERO
from ..strategies.base import StrategyEvaluation, draft_candidate
from .candidate_ranker import score_candidate


@dataclass(frozen=True)
class GenerationResult:
    candidate: Optional[Candidate]
    validation: Optional[GlobalValidation]
    trace: DecisionTrace


class CandidateGenerator:
    """Applies the global hard layer, then scoring. Order is not negotiable:

    strategy evidence -> global hard filters -> score -> grade -> status.
    """

    def __init__(self, config: StrategyConfig):
        self.config = config

    def generate(self, ctx: StrategyContext, evaluation: StrategyEvaluation) -> GenerationResult:
        if evaluation.draft is None:
            trace = DecisionTrace(
                symbol=ctx.symbol,
                evaluation_time=ctx.evaluation_time,
                strategy=evaluation.strategy,
                evidence=evaluation.evidence,
                rejection_reasons=evaluation.rejection_reasons,
                notes=evaluation.notes,
            )
            return GenerationResult(None, None, trace)

        # Re-snap the strategy's levels onto the broker tick grid before the
        # global layer judges the geometry.
        from ..strategies.base import levels_for
        levels, message = levels_for(ctx, evaluation.draft.direction,
                                     evaluation.draft.stop_loss,
                                     evaluation.draft.take_profit)
        entry, stop, target = (levels if levels is not None
                               else (ctx.entry_reference, evaluation.draft.stop_loss,
                                     evaluation.draft.take_profit))
        base = draft_candidate(ctx, evaluation, entry, stop, target)
        validation = apply_global_filters(ctx, base, ctx.profile, self.config)
        score, grade, components = score_candidate(ctx, base, ctx.profile,
                                                   self.config.weights, validation.net_reward_risk)
        reasons: Tuple[RejectionReason, ...] = ()
        status = CandidateStatus.DISCOVERED
        if not validation.passed:
            status = CandidateStatus.REJECTED
            grade = QualityGrade.REJECTED
            reasons = validation.reasons
        elif grade is QualityGrade.REJECTED:
            status = CandidateStatus.REJECTED
            reasons = (RejectionReason.QUALITY_BELOW_THRESHOLD,)
        elif grade is QualityGrade.C:
            # C-grade remains on the watchlist; it is never a trade candidate.
            status = CandidateStatus.DISCOVERED
            reasons = (RejectionReason.QUALITY_BELOW_THRESHOLD,)
        candidate = replace(
            base,
            quality_score=score,
            quality_grade=grade,
            status=status,
            net_reward_risk_ratio=validation.net_reward_risk or ZERO,
            score_components=components,
            evidence=base.evidence + validation.evidence,
            rejection_reasons=reasons,
        )
        trace = DecisionTrace(
            symbol=ctx.symbol,
            evaluation_time=ctx.evaluation_time,
            strategy=evaluation.strategy,
            evidence=candidate.evidence,
            rejection_reasons=reasons,
            notes=evaluation.notes,
        )
        return GenerationResult(candidate, validation, trace)
