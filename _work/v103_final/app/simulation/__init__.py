"""APEX-1M Trade Simulation Engine v1.0.3 — OFFLINE / SHADOW_SIM ONLY.

Consumes validated Strategy Engine signals and an externally issued risk
approval, then simulates hypothetical entries and exits on completed M1 quote
bars.  It has no broker, MT5, network or order-submission capability, never
approves a trade and never touches the operational Foundation database.
"""
from .engine import TradeSimulationEngine
from .enums import ApprovalOrigin, GapClassification
from .market_calendar import MarketCalendar
from .models import (
    CostSchedule,
    DataGap,
    QuoteBar,
    RiskApproval,
    SimulationConfig,
    SimulationResult,
)

__all__ = [
    "ApprovalOrigin", "CostSchedule", "DataGap", "GapClassification",
    "MarketCalendar", "QuoteBar", "RiskApproval", "SimulationConfig",
    "SimulationResult", "TradeSimulationEngine",
]
