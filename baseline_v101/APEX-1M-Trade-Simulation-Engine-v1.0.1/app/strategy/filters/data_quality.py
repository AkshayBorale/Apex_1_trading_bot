"""Market-data integrity gate. Always evaluated before any strategy opinion."""
from __future__ import annotations

from ...market_data.models import QualityState
from ..config import StrategyConfig
from ..enums import EvidenceOutcome, RejectionReason, Requirement
from ..models import Evidence, StrategyContext
from .base import FilterOutcome, fail, ok


def check_market_data(ctx: StrategyContext, config: StrategyConfig) -> FilterOutcome:
    snapshot = ctx.snapshot
    evidence = [
        Evidence("SNAPSHOT_ELIGIBLE", Requirement.MANDATORY,
                 EvidenceOutcome.PASSED if snapshot.strategy_eligible else EvidenceOutcome.FAILED,
                 f"quality={snapshot.quality.state.value}"),
    ]
    if not snapshot.strategy_eligible:
        reasons = []
        if snapshot.quality.state is not QualityState.HEALTHY:
            reasons.append(RejectionReason.DATA_NOT_ELIGIBLE)
        if any("STALE" in reason for reason in snapshot.quality.reasons):
            reasons.append(RejectionReason.STALE_MARKET_DATA)
        if snapshot.m1 is None:
            reasons.append(RejectionReason.M1_NOT_AVAILABLE)
        if snapshot.m5 is None:
            reasons.append(RejectionReason.M5_NOT_AVAILABLE)
        return FilterOutcome(False, tuple(evidence),
                            tuple(reasons) or (RejectionReason.DATA_NOT_ELIGIBLE,))

    profile = ctx.profile
    m1_ok = len(ctx.m1) >= profile.min_history_m1
    m5_ok = len(ctx.m5) >= profile.min_history_m5
    evidence.append(Evidence("M1_HISTORY_SUFFICIENT", Requirement.MANDATORY,
                             EvidenceOutcome.PASSED if m1_ok else EvidenceOutcome.FAILED,
                             f"candles={len(ctx.m1)}, required={profile.min_history_m1}"))
    evidence.append(Evidence("M5_HISTORY_SUFFICIENT", Requirement.MANDATORY,
                             EvidenceOutcome.PASSED if m5_ok else EvidenceOutcome.FAILED,
                             f"candles={len(ctx.m5)}, required={profile.min_history_m5}"))
    if not m1_ok:
        return FilterOutcome(False, tuple(evidence), (RejectionReason.INSUFFICIENT_HISTORY,))
    if not m5_ok:
        return FilterOutcome(False, tuple(evidence), (RejectionReason.M5_NOT_AVAILABLE,
                                                      RejectionReason.INSUFFICIENT_HISTORY))
    if snapshot.metadata is None:
        return fail(RejectionReason.INVALID_METADATA, evidence, "validated metadata missing")
    if snapshot.metadata.version != ctx.metadata.version:
        return fail(RejectionReason.INVALID_METADATA, evidence,
                    "metadata version mismatch between context and snapshot")
    if ctx.m1.evaluation_time != snapshot.snapshot_timestamp:
        return fail(RejectionReason.STALE_MARKET_DATA, evidence,
                    "series evaluation time differs from the snapshot time")
    if ctx.m1_last.end_time > snapshot.snapshot_timestamp:
        return fail(RejectionReason.INCOMPLETE_CANDLE, evidence, "M1 candle ends after evaluation")
    return FilterOutcome(True, tuple(evidence), ())
