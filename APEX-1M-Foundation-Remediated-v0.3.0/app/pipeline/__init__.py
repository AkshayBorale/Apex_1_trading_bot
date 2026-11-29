"""APEX-1M INT-001 orchestration pipeline — OFFLINE / SHADOW_SIM ONLY.

Connects the existing Market Data Engine, Strategy Engine, synthetic research
approval and Trade Simulation Engine through a thin, deterministic
orchestration layer.  No broker, MT5, XM, network or order-submission code.
The operational Foundation approval gate and database are never imported or
called by this package.
"""
from .approval import (
    SYNTHETIC_RESEARCH_POLICY,
    ResearchApprovalPolicy,
    build_research_approval,
    validate_execution_mode,
)
from .config import PipelineConfig
from .errors import (
    ExecutionModeError,
    InternalError,
    MarketDataRejectionError,
    NoTradeDecision,
    PersistenceFailureError,
    PipelineError,
    ReportingFailureError,
    SimulationRejectionError,
    StrategyRejectionError,
)
from .models import PipelineResult, PipelineState, SymbolResult
from .orchestrator import (
    PipelineOrchestrator,
    build_market_data_engine,
    forward_quote_bars,
    orchestrate_symbol,
)

__all__ = [
    "SYNTHETIC_RESEARCH_POLICY",
    "ResearchApprovalPolicy",
    "build_research_approval",
    "validate_execution_mode",
    "PipelineConfig",
    "ExecutionModeError",
    "InternalError",
    "MarketDataRejectionError",
    "NoTradeDecision",
    "PersistenceFailureError",
    "PipelineError",
    "ReportingFailureError",
    "SimulationRejectionError",
    "StrategyRejectionError",
    "PipelineResult",
    "PipelineState",
    "SymbolResult",
    "PipelineOrchestrator",
    "build_market_data_engine",
    "forward_quote_bars",
    "orchestrate_symbol",
]
