"""Immutable typed result models for the INT-001 orchestration layer.

Pipeline states are integration-level only; they do not alter existing
component enums.  All models are frozen dataclasses so downstream objects
cannot be mutated after creation.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Optional, Tuple

from ..market_data.clock import require_utc
from ..market_data.models import QualityState
from ..simulation.models import SimulationResult


class PipelineState(str, Enum):  # type: ignore[misc] - simple closed enum
    """Integration lifecycle states (proposed, INT-001 §9.2).

    These map to existing component outcomes without changing any component
    enum.  A state is terminal when no further stage can follow it.
    """

    RECEIVED = "RECEIVED"
    DATA_VALIDATED = "DATA_VALIDATED"
    DATA_REJECTED = "DATA_REJECTED"
    STRATEGY_EVALUATED = "STRATEGY_EVALUATED"
    NO_TRADE = "NO_TRADE"
    SIGNAL_GENERATED = "SIGNAL_GENERATED"
    APPROVAL_REJECTED = "APPROVAL_REJECTED"
    APPROVED_FOR_RESEARCH_SIMULATION = "APPROVED_FOR_RESEARCH_SIMULATION"
    SIMULATION_COMPLETED = "SIMULATION_COMPLETED"
    SIMULATION_REJECTED = "SIMULATION_REJECTED"
    OUTCOME_RECORDED = "OUTCOME_RECORDED"
    FAILED = "FAILED"

    @property
    def terminal(self) -> bool:
        return self in {
            self.DATA_REJECTED,
            self.NO_TRADE,
            self.APPROVAL_REJECTED,
            self.SIMULATION_REJECTED,
            self.OUTCOME_RECORDED,
            self.FAILED,
        }


@dataclass(frozen=True)
class SymbolResult:
    """Per-symbol pipeline outcome."""

    symbol: str
    state: PipelineState
    evaluation_time: Optional[datetime] = None
    snapshot_quality: Optional[QualityState] = None
    snapshot_identity: Optional[str] = None
    signal_id: Optional[str] = None
    candidate_id: Optional[str] = None
    approval_id: Optional[str] = None
    approval_origin: Optional[str] = None
    simulation_result: Optional[SimulationResult] = None
    rejection_reason: Optional[str] = None
    rejection_detail: str = ""
    data_provenance: Tuple[str, ...] = ()

    def __post_init__(self) -> None:  # noqa: D401
        if self.evaluation_time is not None:
            require_utc(self.evaluation_time)
        object.__setattr__(self, "data_provenance", tuple(self.data_provenance))


@dataclass(frozen=True)
class PipelineResult:
    """Complete typed outcome of one pipeline run.

    Immutable.  The identity chain (snapshot -> candidate -> signal -> approval
    -> trade -> report) is preserved so a reviewer can trace every simulated
    trade to its source.

    ``run_id`` is a SHA-256 digest of (symbol, evaluation_time, equity, mode).
    ``result_digest`` is a SHA-256 digest of the identity chain and decisions
    (run_id, symbol, evaluation_time, signal_id, approval_id, trade ids,
    final equity, config/strategy versions).  Identical inputs produce
    identical digests (deterministic replay).
    """

    run_id: str
    run_mode: str
    symbol: str
    evaluation_time: Optional[datetime]
    state: PipelineState
    market_data_status: str
    snapshot_identity: Optional[str]
    snapshot_quality: Optional[QualityState]
    strategy_result: Optional[object]  # ScanResult, kept opaque
    candidate_ids: Tuple[str, ...]
    signal_ids: Tuple[str, ...]
    approval_ids: Tuple[str, ...]
    approval_origin: Optional[str]
    simulation_result: Optional[SimulationResult]
    trade_outcomes: Tuple[object, ...]  # SimulatedTrade tuples, kept opaque
    rejection_reasons: Tuple[str, ...]
    data_provenance: Tuple[str, ...]
    strategy_version: str
    simulation_config_version: str
    metadata_version: Optional[str]
    reporting_status: str
    report: Optional[dict] = None  # structured simulation report (summarize output)
    result_digest: Optional[str] = None

    def __post_init__(self) -> None:  # noqa: D401
        if self.evaluation_time is not None:
            require_utc(self.evaluation_time)
        for name in ("candidate_ids", "signal_ids", "approval_ids", "trade_outcomes",
                     "rejection_reasons", "data_provenance"):
            object.__setattr__(self, name, tuple(getattr(self, name)))
        if self.report is not None and not isinstance(self.report, dict):
            raise ValueError("report must be a dict or None")
