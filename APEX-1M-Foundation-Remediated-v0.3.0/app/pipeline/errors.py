"""Typed errors for the INT-001 orchestration layer.

Every error preserves the stage, symbol and run identity so a reviewer can
trace why a trade was or was not simulated.  Errors are never silently converted
into successful no-trade outcomes.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


class PipelineError(Exception):
    """Base class for all pipeline errors.

    Attributes:
        stage: pipeline stage where the error occurred.
        symbol: instrument the error relates to.
        run_id: pipeline run identity.
        cause: original exception, if any.
    """

    def __init__(
        self,
        message: str,
        *,
        stage: str,
        symbol: str,
        run_id: str,
        cause: Optional[BaseException] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.stage = stage
        self.symbol = symbol
        self.run_id = run_id
        self.cause = cause

    def __str__(self) -> str:
        base = f"[{self.stage}] {self.symbol} run={self.run_id}: {self.message}"
        if self.cause is not None:
            return f"{base} (caused by {type(self.cause).__name__}: {self.cause})"
        return base


class InvalidInputError(PipelineError):
    """Invalid pipeline input (constructor / run arguments)."""


class ExecutionModeError(PipelineError):
    """Execution mode is not SHADOW_SIM."""


class MarketDataRejectionError(PipelineError):
    """Market data snapshot invalid or unhealthy; Strategy was not called."""


class StrategyRejectionError(PipelineError):
    """Strategy rejected the snapshot or produced no usable signal."""


class NoTradeDecision(PipelineError):
    """Valid no-trade outcome: not an error, reported as a pipeline state.

    Raised internally to short-circuit the flow; callers treat it as a valid
    terminal outcome, never as a failure.
    """


class SyntheticApprovalRejectionError(PipelineError):
    """Synthetic research approval could not be issued or was invalid."""


class SimulationRejectionError(PipelineError):
    """Simulation rejected the signal/approval."""


class PersistenceFailureError(PipelineError):
    """Persistence failure; fail closed, no false success."""


class ReportingFailureError(PipelineError):
    """Reporting failure; explicit, never silent."""


class InternalError(PipelineError):
    """Unexpected internal error; programming defect, never converted to no-trade."""


__all__ = [
    "PipelineError",
    "InvalidInputError",
    "ExecutionModeError",
    "MarketDataRejectionError",
    "StrategyRejectionError",
    "NoTradeDecision",
    "SyntheticApprovalRejectionError",
    "SimulationRejectionError",
    "PersistenceFailureError",
    "ReportingFailureError",
    "InternalError",
]
