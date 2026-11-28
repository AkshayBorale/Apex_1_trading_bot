"""Structural geometry: direction, tick alignment and minimum stop distance."""
from __future__ import annotations

from decimal import Decimal

from ..config import SymbolProfile
from ..enums import Direction, EvidenceOutcome, RejectionReason, Requirement
from ..models import Candidate, Evidence, StrategyContext
from ..numeric import ZERO, safe_div
from .base import FilterOutcome


def check_structure(ctx: StrategyContext, candidate: Candidate,
                    profile: SymbolProfile) -> FilterOutcome:
    evidence = []
    entry = candidate.entry_reference
    stop = candidate.stop_loss
    target = candidate.take_profit
    if candidate.direction is Direction.BUY:
        geometry = stop < entry < target
    else:
        geometry = target < entry < stop
    evidence.append(Evidence("PRICE_GEOMETRY", Requirement.MANDATORY,
                             EvidenceOutcome.PASSED if geometry else EvidenceOutcome.FAILED,
                             f"entry={entry}, stop={stop}, target={target}"))
    if not geometry:
        return FilterOutcome(False, tuple(evidence), (RejectionReason.STOP_INVALID,
                                                      RejectionReason.TARGET_INVALID))

    tick = ctx.metadata.tick_size
    aligned = []
    for label, price in (("ENTRY", entry), ("STOP", stop), ("TARGET", target)):
        try:
            ctx.metadata.validate_price(price)
            aligned.append(True)
        except ValueError:
            aligned.append(False)
    evidence.append(Evidence("TICK_ALIGNMENT", Requirement.MANDATORY,
                             EvidenceOutcome.PASSED if all(aligned) else EvidenceOutcome.FAILED,
                             f"tick_size={tick}"))
    if not all(aligned):
        return FilterOutcome(False, tuple(evidence), (RejectionReason.STOP_INVALID,))

    risk = abs(entry - stop)
    atr = ctx.m5_indicators.atr
    stop_atr = safe_div(risk, atr, ZERO) if atr not in (None, ZERO) else ZERO
    minimum = (atr or ZERO) * profile.min_stop_atr
    meaningful = risk > 0 and risk >= minimum and risk == candidate.risk_distance
    evidence.append(Evidence("MEANINGFUL_STOP_DISTANCE", Requirement.MANDATORY,
                             EvidenceOutcome.PASSED if meaningful else EvidenceOutcome.FAILED,
                             f"risk={risk}, minimum={minimum}, stop_atr={stop_atr}"))
    if not meaningful:
        return FilterOutcome(False, tuple(evidence), (RejectionReason.STOP_INVALID,))

    reward = abs(target - entry)
    reward_matches = reward == candidate.reward_distance
    evidence.append(Evidence("REWARD_DISTANCE_CONSISTENT", Requirement.MANDATORY,
                             EvidenceOutcome.PASSED if reward_matches else EvidenceOutcome.FAILED,
                             f"reward={reward}"))
    if not reward_matches:
        return FilterOutcome(False, tuple(evidence), (RejectionReason.TARGET_INVALID,))
    return FilterOutcome(True, tuple(evidence), ())
