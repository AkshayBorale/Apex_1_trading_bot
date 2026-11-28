"""Candle integrity. Shape requirements stay strategy-specific; this gate only
enforces what every strategy must share."""
from __future__ import annotations

from ...market_data.models import CandleStatus
from ..enums import EvidenceOutcome, RejectionReason, Requirement
from ..models import Evidence, StrategyContext
from .base import FilterOutcome, fail


def check_candles(ctx: StrategyContext) -> FilterOutcome:
    evidence = []
    for label, series in (("M1", ctx.m1), ("M5", ctx.m5)):
        complete = all(candle.status is CandleStatus.COMPLETE for candle in series.candles)
        evidence.append(Evidence(f"{label}_CANDLES_COMPLETE", Requirement.MANDATORY,
                                 EvidenceOutcome.PASSED if complete else EvidenceOutcome.FAILED))
        if not complete:
            return FilterOutcome(False, tuple(evidence), (RejectionReason.INCOMPLETE_CANDLE,))
        valid = all(
            candle.high >= max(candle.open, candle.close, candle.low)
            and candle.low <= min(candle.open, candle.close, candle.high)
            for candle in series.candles
        )
        evidence.append(Evidence(f"{label}_OHLC_VALID", Requirement.MANDATORY,
                                 EvidenceOutcome.PASSED if valid else EvidenceOutcome.FAILED))
        if not valid:
            return FilterOutcome(False, tuple(evidence), (RejectionReason.INVALID_CANDLE,))
    metrics = ctx.m1_indicators.last_candle
    evidence.append(Evidence("ENTRY_CANDLE_METRICS", Requirement.MANDATORY,
                             EvidenceOutcome.PASSED if metrics is not None else EvidenceOutcome.FAILED))
    if metrics is None:
        return FilterOutcome(False, tuple(evidence), (RejectionReason.INSUFFICIENT_HISTORY,))
    if metrics.total_range == 0:
        return fail(RejectionReason.INVALID_CANDLE, evidence, "zero-range entry candle")
    if ctx.m1_last.start_time != ctx.snapshot.m1.start_time:
        return fail(RejectionReason.STALE_MARKET_DATA, evidence,
                    "confirmation candle is not the snapshot's M1 candle")
    return FilterOutcome(True, tuple(evidence), ())
