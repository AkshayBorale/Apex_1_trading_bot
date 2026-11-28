"""Shared strategy scaffolding: draft models, level construction, target selection.

Every strategy returns a ``StrategyEvaluation`` even when it rejects, so that a
failure is always explainable and never silently stops other strategies.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import List, Optional, Sequence, Tuple

from ..config import SymbolProfile
from ..enums import (
    BreakoutEntryMode,
    Direction,
    EvidenceOutcome,
    RejectionReason,
    Requirement,
    StrategyType,
)
from ..models import Candidate, Evidence, StrategyContext, make_candidate_id
from ..numeric import ZERO, quantize_down, quantize_nearest, quantize_up, safe_div


@dataclass(frozen=True)
class StrategyDraft:
    """Proposed structure before global validation and scoring."""

    direction: Direction
    entry_mode: BreakoutEntryMode
    stop_loss: Decimal
    take_profit: Decimal
    evidence: Tuple[Evidence, ...] = ()
    notes: Tuple[str, ...] = ()
    breakout_event_id: Optional[str] = None


@dataclass(frozen=True)
class StrategyEvaluation:
    strategy: StrategyType
    evidence: Tuple[Evidence, ...]
    rejection_reasons: Tuple[RejectionReason, ...]
    draft: Optional[StrategyDraft] = None
    notes: Tuple[str, ...] = ()

    def __post_init__(self):
        if not isinstance(self.strategy, StrategyType):
            raise ValueError("evaluation strategy required")
        object.__setattr__(self, "evidence", tuple(self.evidence))
        object.__setattr__(self, "rejection_reasons", tuple(dict.fromkeys(self.rejection_reasons)))
        object.__setattr__(self, "notes", tuple(self.notes))

    @property
    def produced(self) -> bool:
        return self.draft is not None

    @property
    def failed_mandatory(self) -> Tuple[str, ...]:
        return tuple(item.code for item in self.evidence if item.mandatory_failure)


def ev(code: str, passed: bool, requirement: Requirement = Requirement.MANDATORY,
       detail: str = "") -> Evidence:
    return Evidence(code, requirement,
                    EvidenceOutcome.PASSED if passed else EvidenceOutcome.FAILED, detail)


def ev_missing(code: str, requirement: Requirement = Requirement.OPTIONAL,
               detail: str = "") -> Evidence:
    return Evidence(code, requirement, EvidenceOutcome.MISSING, detail)


def levels_for(ctx: StrategyContext, direction: Direction, stop_raw: Decimal,
               target_raw: Decimal) -> Tuple[Optional[Tuple[Decimal, Decimal, Decimal]], str]:
    """Snap a proposal onto the broker tick grid conservatively.

    - entry snaps to the nearest tick around the executable mid;
    - the stop always snaps *away* from the entry (never closer);
    - the target always snaps *toward* the entry (never farther).

    Quantisation therefore can only worsen the reward/risk, never improve it.
    """
    tick = ctx.metadata.tick_size
    entry = quantize_nearest(ctx.entry_reference, tick)
    if direction is Direction.BUY:
        stop = quantize_down(stop_raw, tick)
        target = quantize_down(target_raw, tick)
        if stop >= entry:
            return None, "stop is not below the entry"
        if target <= entry:
            return None, "target is not above the entry"
    else:
        stop = quantize_up(stop_raw, tick)
        target = quantize_up(target_raw, tick)
        if stop <= entry:
            return None, "stop is not above the entry"
        if target >= entry:
            return None, "target is not below the entry"
    return (entry, stop, target), ""


def next_obstacle(ctx: StrategyContext, direction: Direction,
                  price: Decimal) -> Optional[Decimal]:
    """Nearest confirmed structural level beyond ``price`` in the trade direction."""
    structure = ctx.m5_indicators.structure
    if structure is None:
        return None
    if direction is Direction.BUY:
        candidates = [level for level in structure.swing_highs if level > price]
        return min(candidates) if candidates else None
    candidates = [level for level in structure.swing_lows if level < price]
    return max(candidates) if candidates else None


def choose_target(ctx: StrategyContext, direction: Direction, entry: Decimal, risk: Decimal,
                  profile: SymbolProfile
                  ) -> Tuple[Optional[Decimal], Tuple[RejectionReason, ...], Optional[str]]:
    """Structural target when one exists; otherwise a documented R projection.

    A closer structural obstacle is never overridden: the setup is rejected
    instead of inventing a target beyond the obstacle to manufacture a ratio.
    """
    from ..costs import estimate_cost, required_gross_reward
    cost = estimate_cost(ctx)
    obstacle = next_obstacle(ctx, direction, entry)
    minimum_reward = required_gross_reward(risk, cost, profile.min_reward_risk) or \
        risk * profile.min_reward_risk
    if obstacle is not None:
        distance = (obstacle - entry) if direction is Direction.BUY else (entry - obstacle)
        if distance >= minimum_reward:
            return obstacle, (), "structural obstacle"
        return None, (RejectionReason.RR_BELOW_MINIMUM,), (
            f"nearest structural obstacle is only {distance} away; required {minimum_reward}")
    projection = (entry + risk * profile.target_r_multiple if direction is Direction.BUY
                  else entry - risk * profile.target_r_multiple)
    return projection, (), "ATR risk projection (no structural obstacle available)"


def extension_atr(ctx: StrategyContext, price: Decimal) -> Optional[Decimal]:
    """Distance from the EMA20 value zone, in ATR units (chase detector)."""
    ema_fast = ctx.m5_indicators.ema_fast
    atr = ctx.m5_indicators.atr
    if ema_fast is None or atr is None or atr <= 0:
        return None
    return abs(price - ema_fast) / atr


def stop_distance_atr(ctx: StrategyContext, stop: Decimal, entry: Decimal) -> Optional[Decimal]:
    atr = ctx.m5_indicators.atr
    if atr is None or atr <= 0:
        return None
    return abs(entry - stop) / atr


def recent_extremes(ctx: StrategyContext, bars: int) -> Tuple[Decimal, Decimal]:
    window = ctx.m1.last_n(bars)
    if not window:
        last = ctx.m1_last
        return last.low, last.high
    return min(candle.low for candle in window), max(candle.high for candle in window)


class StrategyBase:
    """Base class: subclasses implement ``_evaluate`` and never mutate state."""

    strategy_type: StrategyType

    def evaluate(self, ctx: StrategyContext) -> StrategyEvaluation:
        if ctx.profile.atr_period <= 0:
            raise ValueError("invalid profile")
        try:
            return self._evaluate(ctx)
        except ValueError as exc:
            # A strategy-local arithmetic failure is a rejection, not a crash:
            # other strategies must still evaluate this snapshot.
            return StrategyEvaluation(
                strategy=self.strategy_type,
                evidence=(ev("STRATEGY_EVALUABLE", False, detail=str(exc)),),
                rejection_reasons=(RejectionReason.INSUFFICIENT_HISTORY,),
                notes=(f"strategy evaluation unavailable: {exc}",),
            )

    def _evaluate(self, ctx: StrategyContext) -> StrategyEvaluation:  # pragma: no cover
        raise NotImplementedError

    def _reject(self, evidence: Sequence[Evidence],
                reasons: Sequence[RejectionReason],
                notes: Sequence[str] = ()) -> StrategyEvaluation:
        return StrategyEvaluation(self.strategy_type, tuple(evidence),
                                  tuple(reasons), None, tuple(notes))

    def _accept(self, draft: StrategyDraft) -> StrategyEvaluation:
        return StrategyEvaluation(self.strategy_type, draft.evidence, (), draft, draft.notes)


def draft_candidate(ctx: StrategyContext, evaluation: StrategyEvaluation,
                    entry: Decimal, stop: Decimal, target: Decimal) -> Candidate:
    """Assemble the discovered candidate. Global filters and scoring run later."""
    from ..models import Candidate as _Candidate
    from ..models import ScoreComponent
    from ..enums import CandidateStatus, QualityGrade
    if evaluation.draft is None:
        raise ValueError("cannot build a candidate from a rejected evaluation")
    risk = abs(entry - stop)
    reward = abs(target - entry)
    ratio = safe_div(reward, risk, ZERO) or ZERO
    return _Candidate(
        candidate_id=make_candidate_id(ctx.symbol, evaluation.strategy, evaluation.draft.direction,
                                       ctx.m1_last.start_time, evaluation.draft.entry_mode),
        symbol=ctx.symbol,
        strategy=evaluation.strategy,
        direction=evaluation.draft.direction,
        entry_mode=evaluation.draft.entry_mode,
        regime=ctx.regime.regime,
        evaluation_time=ctx.evaluation_time,
        confirmation_candle_start=ctx.m1_last.start_time,
        entry_reference=entry,
        stop_loss=stop,
        take_profit=target,
        risk_distance=risk,
        reward_distance=reward,
        reward_risk_ratio=ratio,
        quality_score=ZERO,
        quality_grade=QualityGrade.REJECTED,
        status=CandidateStatus.DISCOVERED,
        score_components=(),
        evidence=tuple(evaluation.draft.evidence),
        rejection_reasons=(),
        source_snapshot_timestamp=ctx.snapshot.snapshot_timestamp,
        metadata_version=ctx.metadata.version,
        source_snapshot_quality=ctx.snapshot.quality.state.value,
        source_snapshot_eligible=bool(ctx.snapshot.strategy_eligible),
        breakout_event_id=evaluation.draft.breakout_event_id,
        notes=tuple(evaluation.draft.notes),
    )
