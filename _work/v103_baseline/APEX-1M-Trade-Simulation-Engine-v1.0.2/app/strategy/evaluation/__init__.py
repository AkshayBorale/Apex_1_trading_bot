"""Offline outcome evaluation and reporting."""
from .outcome_tracker import (
    TradeOutcome,
    outcomes_from_signals,
    track_outcome,
    validate_forward_candles,
)
from .performance_metrics import PerformanceSummary, cost_sensitivity, summarize
from .strategy_report import (
    CandidateFrequency,
    build_report,
    candidate_frequency,
    rejection_breakdown,
)

__all__ = [
    "CandidateFrequency", "PerformanceSummary", "TradeOutcome", "build_report",
    "candidate_frequency", "cost_sensitivity", "outcomes_from_signals",
    "rejection_breakdown", "summarize", "track_outcome", "validate_forward_candles",
]
