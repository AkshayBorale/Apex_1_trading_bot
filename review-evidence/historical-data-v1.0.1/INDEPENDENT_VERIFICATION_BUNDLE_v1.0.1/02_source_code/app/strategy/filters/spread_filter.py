"""Spread guard.

The protected invariant is ``current_spread / stop_distance <= 0.20``. It is
imported from ``app.config`` and is never replaced, relaxed or re-derived from
ATR. The instrument profile may add a tighter absolute tick cap; it can never
loosen the 20% rule.
"""
from __future__ import annotations

from decimal import Decimal

from ..config import CAPITAL_PROTECTION, SymbolProfile
from ..enums import EvidenceOutcome, RejectionReason, Requirement
from ..models import Evidence, StrategyContext
from ..numeric import ZERO, safe_div
from .base import FilterOutcome, fail, ok

PROTECTED_SPREAD_STOP_RATIO = Decimal(str(CAPITAL_PROTECTION["spread_sl_guard_ratio"]))


def check_spread(ctx: StrategyContext, profile: SymbolProfile,
                 risk_distance: Decimal) -> FilterOutcome:
    spread = ctx.spread_price
    if risk_distance <= 0:
        return fail(RejectionReason.STOP_INVALID, (), "stop distance must be positive")
    if spread is None:
        return fail(RejectionReason.SPREAD_TOO_HIGH, (),
                    "validated bid/ask unavailable for spread evaluation")
    if spread < 0:
        return fail(RejectionReason.SPREAD_TOO_HIGH, (), "negative spread")
    ratio = safe_div(spread, risk_distance)
    ticks = safe_div(spread, ctx.tick_size)
    evidence = [
        Evidence("SPREAD_TO_STOP_RATIO", Requirement.MANDATORY,
                 EvidenceOutcome.PASSED if ratio is not None and ratio <= PROTECTED_SPREAD_STOP_RATIO
                 else EvidenceOutcome.FAILED,
                 f"ratio={ratio}, protected_limit={PROTECTED_SPREAD_STOP_RATIO}"),
        Evidence("SPREAD_TICKS_LIMIT", Requirement.MANDATORY,
                 EvidenceOutcome.PASSED if ticks is not None and ticks <= profile.spread_limit_ticks
                 else EvidenceOutcome.FAILED,
                 f"ticks={ticks}, limit={profile.spread_limit_ticks}"),
    ]
    if ratio is None or ratio > PROTECTED_SPREAD_STOP_RATIO:
        return FilterOutcome(False, tuple(evidence), (RejectionReason.SPREAD_TOO_HIGH,))
    if ticks is None or ticks > profile.spread_limit_ticks:
        return FilterOutcome(False, tuple(evidence), (RejectionReason.SPREAD_TOO_HIGH,))
    return FilterOutcome(True, tuple(evidence), ())


def check_snapshot_spread_state(ctx: StrategyContext) -> FilterOutcome:
    spread = ctx.snapshot.spread
    if spread is None:
        return fail(RejectionReason.SPREAD_TOO_HIGH, (), "spread metrics missing")
    if spread.state == "SPREAD_REJECTED":
        return fail(RejectionReason.SPREAD_TOO_HIGH, (), "engine marked spread rejected")
    if spread.state == "SPREAD_METADATA_UNAVAILABLE":
        return fail(RejectionReason.INVALID_METADATA, (), "spread metadata unavailable")
    return ok(Evidence("SPREAD_STATE", Requirement.MANDATORY, EvidenceOutcome.PASSED,
                       spread.state))
