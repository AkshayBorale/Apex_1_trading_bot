"""Opportunity scanner.

One scanner pass per completed M1 candle and instrument. Every strategy
eligible for the detected regime is evaluated **independently**; one strategy's
failure never stops another from evaluating the same snapshot.
"""
from __future__ import annotations

from datetime import timedelta
from typing import List, Optional, Sequence, Tuple

from ..config import StrategyConfig, strategies_for_regime
from ..enums import CandidateStatus, EvidenceOutcome, QualityGrade, RejectionReason, Requirement
from ..filters import check_market_data
from ..models import Candidate, DecisionTrace, Evidence, ScanResult, StrategyContext
from ..numeric import ZERO
from ..strategies import build_strategy
from .candidate_generator import CandidateGenerator
from .candidate_ranker import rank_candidates, select_candidates
from .deduplicator import Deduplicator
from .watchlist import Watchlist, WatchlistState


class OpportunityScanner:
    def __init__(self, config: StrategyConfig, deduplicator: Optional[Deduplicator] = None,
                 watchlist: Optional[Watchlist] = None):
        if not isinstance(config, StrategyConfig):
            raise ValueError("StrategyConfig required")
        self.config = config
        self.generator = CandidateGenerator(config)
        self.deduplicator = deduplicator or Deduplicator()
        self.watchlist = watchlist or Watchlist(capacity=config.watchlist_capacity)

    def eligible_strategies(self, ctx: StrategyContext) -> Tuple:
        allowed = set(strategies_for_regime(ctx.regime.regime))
        return tuple(item for item in ctx.profile.enabled_strategies if item in allowed)

    def scan(self, ctx: StrategyContext, select_portfolio: bool = True) -> ScanResult:
        profile = ctx.profile
        self.watchlist.expire(ctx.evaluation_time)
        data_quality = check_market_data(ctx, self.config)
        candidates: List[Candidate] = []
        traces: List[DecisionTrace] = []
        notes: List[str] = []

        if not data_quality.passed:
            trace = DecisionTrace(
                symbol=ctx.symbol, evaluation_time=ctx.evaluation_time, strategy=None,
                evidence=data_quality.evidence, rejection_reasons=data_quality.reasons,
                notes=("NO_STRATEGY_EVALUATED_DATA_INELIGIBLE",),
            )
            return ScanResult(
                symbol=ctx.symbol, evaluation_time=ctx.evaluation_time, regime=ctx.regime,
                candidates=(), qualified=(), selected=(), not_selected=(), rejected=(),
                traces=(trace,), no_trade=True,
                no_trade_reasons=data_quality.reasons or (RejectionReason.DATA_NOT_ELIGIBLE,),
                notes=("DATA_NOT_ELIGIBLE",),
            )

        strategies = self.eligible_strategies(ctx)
        notes.append("REGIME=" + ctx.regime.regime.value)
        if not strategies:
            reason = (RejectionReason.UNKNOWN_REGIME
                      if ctx.regime.regime.value == "UNKNOWN"
                      else RejectionReason.REGIME_NOT_ELIGIBLE)
            trace = DecisionTrace(
                symbol=ctx.symbol, evaluation_time=ctx.evaluation_time, strategy=None,
                evidence=ctx.regime.evidence, rejection_reasons=(reason,),
                notes=("NO_STRATEGY_ELIGIBLE_FOR_REGIME",),
            )
            return ScanResult(
                symbol=ctx.symbol, evaluation_time=ctx.evaluation_time, regime=ctx.regime,
                traces=(trace,), no_trade=True, no_trade_reasons=(reason,),
                notes=tuple(notes),
            )
        notes.append("STRATEGIES=" + ",".join(item.value for item in strategies))

        for strategy_type in strategies:
            evaluation = build_strategy(strategy_type).evaluate(ctx)
            result = self.generator.generate(ctx, evaluation)
            traces.append(result.trace)
            if result.candidate is not None:
                candidates.append(result.candidate)

        # A failing strategy must leave a trace but must not remove the others.
        dedupe = self.deduplicator.resolve(
            [item for item in candidates if item.status is not CandidateStatus.REJECTED])
        kept = list(dedupe.kept)

        # C-grade candidates stay on the watchlist; they are never actionable.
        for candidate in list(kept):
            if candidate.quality_grade is QualityGrade.C:
                kept.remove(candidate)
                self.watchlist.put(self._watch_from_candidate(ctx, candidate))
        for candidate in dedupe.duplicates:
            candidates.append(candidate)
        for candidate in dedupe.conflicts:
            candidates.append(candidate)

        qualified = [item.with_status(CandidateStatus.QUALIFIED)
                     for item in kept if item.quality_grade in (QualityGrade.A, QualityGrade.B)]

        selected: Tuple[Candidate, ...] = ()
        deferred: Tuple[Candidate, ...] = ()
        if select_portfolio:
            selected, deferred = select_candidates(qualified, self.config.max_concurrent_positions)
        elif qualified:
            selected = rank_candidates(qualified)

        status_by_id = {}
        for candidate in selected:
            status_by_id[candidate.candidate_id] = candidate
        for candidate in deferred:
            status_by_id[candidate.candidate_id] = candidate
        for candidate in qualified:
            if candidate.candidate_id not in status_by_id:
                status_by_id[candidate.candidate_id] = candidate

        final_candidates = []
        for candidate in candidates:
            final_candidates.append(status_by_id.get(candidate.candidate_id, candidate))
        qualified_final = tuple(status_by_id[item.candidate_id] for item in qualified)
        rejected_final = tuple(item for item in final_candidates
                               if item.status is CandidateStatus.REJECTED)
        not_selected = tuple(item for item in qualified_final
                             if item.status is CandidateStatus.NOT_SELECTED)

        no_trade = not selected
        no_trade_reasons: Tuple[RejectionReason, ...] = ()
        if no_trade:
            reasons: List[RejectionReason] = []
            for candidate in final_candidates:
                reasons.extend(candidate.rejection_reasons)
            for trace in traces:
                if not trace.evidence:
                    reasons.extend(trace.rejection_reasons)
            if not reasons:
                reasons = [RejectionReason.QUALITY_BELOW_THRESHOLD]
            no_trade_reasons = tuple(dict.fromkeys(reasons))

        return ScanResult(
            symbol=ctx.symbol,
            evaluation_time=ctx.evaluation_time,
            regime=ctx.regime,
            candidates=tuple(final_candidates),
            qualified=qualified_final,
            selected=selected,
            not_selected=not_selected,
            rejected=rejected_final,
            traces=tuple(traces),
            no_trade=no_trade,
            no_trade_reasons=no_trade_reasons,
            notes=tuple(notes),
        )

    def _watch_from_candidate(self, ctx: StrategyContext, candidate: Candidate):
        profile = ctx.profile
        return self.watchlist.observe(
            key=candidate.candidate_id,
            symbol=candidate.symbol,
            strategy=candidate.strategy,
            direction=candidate.direction,
            now=ctx.evaluation_time,
            setup_level=candidate.entry_reference,
            expires_in=timedelta(minutes=profile.watchlist_setup_expiry_minutes),
            state=WatchlistState.AWAITING_CONFIRMATION,
            confirmation_condition="confirmed quality grade A or B on a later completed candle",
            invalidation_condition="structural level invalidated or regime changed",
        )
