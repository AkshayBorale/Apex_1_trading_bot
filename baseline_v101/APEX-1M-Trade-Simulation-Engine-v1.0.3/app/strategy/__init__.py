"""APEX-1M Strategy Engine v1.0.1 — OFFLINE / SHADOW_SIM ONLY.

No MT5 terminal, no XM connectivity, no broker web requests, no order placement. The
engine proposes hypothetical entries, structural stops/targets and a transparent
quality score; the existing risk engine keeps sole approval authority.
"""
from .config import (
    CAPITAL_PROTECTION,
    CONFIG_VERSION,
    DEFAULT_PROFILES,
    PROFILE_STATUS,
    SCORING_VERSION,
    STRATEGY_VERSION,
    ScoringWeights,
    StrategyConfig,
    SymbolProfile,
    default_config,
    strategies_for_regime,
)
from .engine import MarketScanResult, StrategyEngine
from .enums import (
    BreakoutEntryMode,
    CandidateStatus,
    Direction,
    OutcomeResult,
    QualityGrade,
    Regime,
    RejectionReason,
    Requirement,
    Session,
    StrategyType,
    VolatilityClass,
    WatchlistState,
)
from .models import (
    Candidate,
    CandleMetrics,
    DecisionTrace,
    Evidence,
    IndicatorSnapshot,
    MarketSeries,
    RegimeAssessment,
    ScanResult,
    ScoreComponent,
    StrategyContext,
    StrategySignal,
)
from .opportunity.scanner import OpportunityScanner
from .signals import build_signal, validate_signal

__all__ = [
    "BreakoutEntryMode", "CAPITAL_PROTECTION", "CONFIG_VERSION", "Candidate",
    "CandidateStatus", "CandleMetrics", "DEFAULT_PROFILES", "DecisionTrace",
    "Direction", "Evidence", "IndicatorSnapshot", "MarketScanResult", "MarketSeries",
    "OpportunityScanner", "OutcomeResult", "PROFILE_STATUS", "QualityGrade", "Regime",
    "RegimeAssessment", "RejectionReason", "Requirement", "SCORING_VERSION",
    "STRATEGY_VERSION", "ScanResult", "ScoreComponent", "ScoringWeights", "Session",
    "StrategyConfig", "StrategyContext", "StrategyEngine", "StrategySignal",
    "StrategyType", "SymbolProfile", "VolatilityClass", "WatchlistState", "build_signal",
    "default_config", "strategies_for_regime", "validate_signal",
]
