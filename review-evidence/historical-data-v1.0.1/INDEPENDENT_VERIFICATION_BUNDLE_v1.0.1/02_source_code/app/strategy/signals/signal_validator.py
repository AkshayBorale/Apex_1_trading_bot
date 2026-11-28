"""Independent final validation of a produced signal (STRAT-05).

A signal derived from one snapshot must carry *exactly* that snapshot's
timestamp: both fields timezone-aware UTC and equal.  Earlier or later is a
mismatch, not an ordering.  The signal may not claim HEALTHY quality unless its
candidate came from a validated, strategy-eligible snapshot.

This is *not* a risk approval and carries no execution authority.
"""
from __future__ import annotations

from datetime import timezone
from typing import List, Optional

from ...market_data.models import SymbolMetadata
from ..config import SymbolProfile
from ..enums import Direction
from ..models import StrategySignal


def _is_utc(value) -> bool:
    return (value is not None and value.tzinfo is not None
            and value.utcoffset() == timezone.utc.utcoffset(None))


def validate_signal(signal: StrategySignal, profile: SymbolProfile,
                    metadata: Optional[SymbolMetadata] = None) -> List[str]:
    """Return a list of problems. An empty list means the signal is internally valid."""
    problems: List[str] = []
    if not isinstance(signal, StrategySignal):
        return ["SIGNAL_REQUIRED"]
    if not _is_utc(signal.evaluation_time):
        problems.append("EVALUATION_TIME_NOT_UTC")
    if not _is_utc(signal.source_snapshot_timestamp):
        problems.append("SNAPSHOT_TIME_NOT_UTC")
    if signal.evaluation_time != signal.source_snapshot_timestamp:
        problems.append("EVALUATION_TIME_MISMATCH")
    if signal.source_snapshot_quality != "HEALTHY":
        problems.append("SNAPSHOT_NOT_ELIGIBLE")
    if signal.symbol != profile.symbol:
        problems.append("SYMBOL_PROFILE_MISMATCH")
    if signal.risk_distance <= 0:
        problems.append("RISK_DISTANCE_NOT_POSITIVE")
    if signal.reward_distance <= 0:
        problems.append("REWARD_DISTANCE_NOT_POSITIVE")
    expected_risk = abs(signal.entry_reference - signal.stop_loss)
    expected_reward = abs(signal.take_profit - signal.entry_reference)
    if expected_risk != signal.risk_distance:
        problems.append("RISK_DISTANCE_MISMATCH")
    if expected_reward != signal.reward_distance:
        problems.append("REWARD_DISTANCE_MISMATCH")
    if signal.direction is Direction.BUY:
        if not signal.stop_loss < signal.entry_reference < signal.take_profit:
            problems.append("BUY_GEOMETRY_INVALID")
    else:
        if not signal.take_profit < signal.entry_reference < signal.stop_loss:
            problems.append("SELL_GEOMETRY_INVALID")
    if signal.reward_risk_ratio < profile.min_reward_risk:
        problems.append("GROSS_RR_BELOW_MINIMUM")
    if metadata is not None:
        for label, price in (("entry", signal.entry_reference), ("stop", signal.stop_loss),
                             ("target", signal.take_profit)):
            try:
                metadata.validate_price(price)
            except ValueError:
                problems.append(f"{label.upper()}_NOT_TICK_ALIGNED")
        if signal.metadata_version is None:
            problems.append("MISSING_METADATA_VERSION")
        elif signal.metadata_version != metadata.version:
            problems.append("METADATA_VERSION_MISMATCH")
    if not signal.signal_id or not signal.candidate_id:
        problems.append("MISSING_IDENTITY")
    for name in ("strategy_version", "config_version", "scoring_version"):
        value = getattr(signal, name)
        if type(value) is not str or not value:
            problems.append(f"MISSING_{name.upper()}")
    if signal.quality_grade.value not in ("A", "B"):
        problems.append("GRADE_NOT_ELIGIBLE")
    return problems
