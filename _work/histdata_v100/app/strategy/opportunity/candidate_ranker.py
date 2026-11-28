"""Transparent, versioned quality scoring and deterministic ranking.

The score is *quality*, not probability. 90/100 is not a 90% chance of winning.
No score can override a hard filter: rejected candidates are graded REJECTED
regardless of their evidence strength.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Dict, List, Optional, Sequence, Tuple

from ..config import ScoringWeights, SymbolProfile
from ..enums import (
    CandidateStatus,
    Direction,
    QualityGrade,
    Regime,
    RejectionReason,
    StrategyType,
)
from ..models import Candidate, ScoreComponent, StrategyContext
from ..numeric import ONE, ZERO, clamp, safe_div

# How well each strategy's thesis fits each regime (0..1). Eligibility is
# decided separately; this only shapes quality.
_STRATEGY_REGIME_FIT: Dict[Tuple[StrategyType, Regime], Decimal] = {}


def _fit_table() -> Dict[Tuple[StrategyType, Regime], Decimal]:
    TREND = (Regime.TREND_BULLISH, Regime.TREND_BEARISH)
    table = {}
    for regime in TREND:
        table[(StrategyType.TREND_CONTINUATION, regime)] = Decimal("1.00")
        table[(StrategyType.MOMENTUM_CONTINUATION, regime)] = Decimal("0.95")
        table[(StrategyType.BREAKOUT, regime)] = Decimal("0.70")
        table[(StrategyType.BREAKOUT_RETEST, regime)] = Decimal("0.65")
    table[(StrategyType.BREAKOUT, Regime.BREAKOUT_CONFIRMED)] = Decimal("1.00")
    table[(StrategyType.BREAKOUT_RETEST, Regime.BREAKOUT_CONFIRMED)] = Decimal("0.95")
    table[(StrategyType.MOMENTUM_CONTINUATION, Regime.BREAKOUT_CONFIRMED)] = Decimal("0.90")
    table[(StrategyType.BREAKOUT, Regime.BREAKOUT_SETUP)] = Decimal("0.85")
    table[(StrategyType.BREAKOUT_RETEST, Regime.BREAKOUT_SETUP)] = Decimal("0.80")
    table[(StrategyType.RANGE_REVERSAL, Regime.RANGE)] = Decimal("1.00")
    table[(StrategyType.BREAKOUT, Regime.RANGE)] = Decimal("0.70")
    table[(StrategyType.BREAKOUT_RETEST, Regime.RANGE)] = Decimal("0.70")
    table[(StrategyType.RANGE_REVERSAL, Regime.LOW_VOLATILITY)] = Decimal("0.75")
    table[(StrategyType.BREAKOUT, Regime.LOW_VOLATILITY)] = Decimal("0.60")
    table[(StrategyType.RANGE_REVERSAL, Regime.TRANSITION)] = Decimal("0.50")
    table[(StrategyType.BREAKOUT_RETEST, Regime.TRANSITION)] = Decimal("0.55")
    return table


_STRATEGY_REGIME_FIT = _fit_table()


def _structure_component(ctx: StrategyContext, direction: Direction) -> Optional[Decimal]:
    structure = ctx.m5_indicators.structure
    if structure is None:
        return None
    if ctx.regime.regime in (Regime.RANGE, Regime.BREAKOUT_SETUP, Regime.BREAKOUT_CONFIRMED):
        state = ctx.m5_indicators.range_state
        if state is None or state.high is None:
            return None
        touches = min(state.touches_high, state.touches_low)
        return clamp(Decimal("0.45") + Decimal(touches) / Decimal(8))
    if structure.trend == "BULLISH":
        return ONE if direction is Direction.BUY else ZERO
    if structure.trend == "BEARISH":
        return ONE if direction is Direction.SELL else ZERO
    if structure.trend == "MIXED":
        return Decimal("0.30")
    return Decimal("0.15")


def _regime_component(ctx: StrategyContext, candidate_strategy: StrategyType) -> Optional[Decimal]:
    fit = _STRATEGY_REGIME_FIT.get((candidate_strategy, ctx.regime.regime))
    if fit is None:
        return None
    return clamp(fit * (Decimal("0.5") + ctx.regime.confidence / Decimal(2)))


def _entry_component(ctx: StrategyContext, direction: Direction) -> Optional[Decimal]:
    """Entry-candle evidence. Both momentum candles (large body) and rejection
    candles (large directional wick) are valid confirmation shapes."""
    metrics = ctx.m1_indicators.last_candle
    if metrics is None:
        return None
    if direction is Direction.BUY:
        alignment = metrics.close_location
        shape = max(metrics.body_ratio, metrics.lower_wick_ratio)
    else:
        alignment = Decimal(1) - metrics.close_location
        shape = max(metrics.body_ratio, metrics.upper_wick_ratio)
    return clamp(clamp(shape) * Decimal("0.5") + clamp(alignment) * Decimal("0.5"))


def _momentum_component(ctx: StrategyContext, direction: Direction,
                        profile: SymbolProfile) -> Optional[Decimal]:
    """Momentum evidence measured as deviation from the neutral reading.

    A low ADX is *neutral*, not adverse: in a range it is the expected state and
    must not by itself push a structurally valid range reversal below the
    eligibility threshold.
    """
    m5 = ctx.m5_indicators
    parts: List[Decimal] = []
    if m5.rsi is not None:
        strength = ((m5.rsi - Decimal(50)) / Decimal(50) if direction is Direction.BUY
                    else (Decimal(50) - m5.rsi) / Decimal(50))
        parts.append(clamp(Decimal("0.5") + Decimal("0.35") * clamp(strength, Decimal("-1"), ONE)))
    if m5.adx is not None:
        threshold = profile.adx_trend_threshold
        ceiling = max(Decimal(40), threshold + Decimal(10))
        excess = clamp((m5.adx - threshold) / (ceiling - threshold))
        parts.append(clamp(Decimal("0.5") + Decimal("0.5") * excess))
    if not parts:
        return None
    return clamp(sum(parts, ZERO) / Decimal(len(parts)))


def _volume_component(ctx: StrategyContext, profile: SymbolProfile) -> Optional[Decimal]:
    relative = ctx.m1_indicators.relative_volume
    if relative is None:
        return None
    return clamp((relative - Decimal("0.6")) / Decimal("0.9"))


def _volatility_component(ctx: StrategyContext) -> Optional[Decimal]:
    from ..regime.volatility_detector import volatility_score
    return volatility_score(ctx.regime.volatility)


def _rr_component(net_rr: Optional[Decimal], profile: SymbolProfile) -> Optional[Decimal]:
    if net_rr is None:
        return None
    ceiling = profile.min_reward_risk * Decimal("1.6")
    return clamp(net_rr / ceiling)


def score_candidate(ctx: StrategyContext, candidate: Candidate, profile: SymbolProfile,
                    weights: ScoringWeights,
                    net_rr: Optional[Decimal]) -> Tuple[Decimal, QualityGrade, Tuple[ScoreComponent, ...]]:
    values = {
        "structure": _structure_component(ctx, candidate.direction),
        "regime": _regime_component(ctx, candidate.strategy),
        "entry": _entry_component(ctx, candidate.direction),
        "momentum": _momentum_component(ctx, candidate.direction, profile),
        "volume": _volume_component(ctx, profile),
        "volatility": _volatility_component(ctx),
        "reward_risk": _rr_component(net_rr, profile),
    }
    components = []
    weighted_total = ZERO
    weight_sum = ZERO
    for name, weight in weights.items():
        value = values.get(name)
        components.append(ScoreComponent(name, weight, value,
                                         "" if value is not None else "evidence unavailable"))
        if value is None:
            continue
        weighted_total += value * weight
        weight_sum += weight
    if weight_sum == 0:
        return ZERO, QualityGrade.REJECTED, tuple(components)
    # Renormalise across *present* evidence only: a missing optional component
    # never contributes positive points and never silently counts as zero either.
    score = clamp(weighted_total / weight_sum) * Decimal(100)
    if score >= profile.score_a:
        grade = QualityGrade.A
    elif score >= profile.score_b:
        grade = QualityGrade.B
    elif score >= profile.score_c:
        grade = QualityGrade.C
    else:
        grade = QualityGrade.REJECTED
    return score, grade, tuple(components)


_GRADE_ORDER = {QualityGrade.A: 0, QualityGrade.B: 1, QualityGrade.C: 2, QualityGrade.REJECTED: 3}


def rank_candidates(candidates: Sequence[Candidate]) -> Tuple[Candidate, ...]:
    """Deterministic ordering: grade, score, net reward/risk, then candidate id."""
    return tuple(sorted(candidates, key=lambda item: (
        _GRADE_ORDER[item.quality_grade],
        -item.quality_score,
        -item.net_reward_risk_ratio,
        item.candidate_id,
    )))


def select_candidates(candidates: Sequence[Candidate], limit: int
                      ) -> Tuple[Tuple[Candidate, ...], Tuple[Candidate, ...]]:
    """Portfolio-shaped selection: never more than ``limit`` simultaneous intents,
    never two contradictory intents for the same symbol."""
    if type(limit) is not int or limit < 1:
        raise ValueError("selection limit must be a positive integer")
    ordered = rank_candidates([item for item in candidates if item.is_actionable])
    selected: List[Candidate] = []
    deferred: List[Candidate] = []
    directions: Dict[str, Direction] = {}
    for candidate in ordered:
        if len(selected) >= limit:
            deferred.append(candidate.with_status(
                CandidateStatus.NOT_SELECTED, (RejectionReason.PORTFOLIO_CONSTRAINT,)))
            continue
        existing = directions.get(candidate.symbol)
        if existing is not None and existing is not candidate.direction:
            deferred.append(candidate.with_status(CandidateStatus.REJECTED,
                                                  (RejectionReason.CONFLICTING_SIGNAL,)))
            continue
        directions[candidate.symbol] = candidate.direction
        selected.append(candidate.with_status(CandidateStatus.SELECTED))
    return tuple(selected), tuple(deferred)
