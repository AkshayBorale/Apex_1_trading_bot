"""INT-001 pipeline configuration.

All pipeline-level configuration is explicit and immutable.  The only supported
execution mode is `ExecutionMode.SHADOW_SIM`; any other mode is refused at run
time and never falls back to another mode.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from ..config import ExecutionMode
from ..market_data.config import MarketDataConfig
from ..simulation.enums import ApprovalOrigin
from ..simulation.models import CostSchedule
from .errors import ExecutionModeError

SYNTHETIC_RESEARCH_POLICY = "SYNTHETIC_RESEARCH_POLICY"
"""Source label applied to every synthetic research approval issued by the
orchestrator.  It is never described as Foundation authority."""


@dataclass(frozen=True)
class PipelineConfig:
    """Configuration for the INT-001 orchestration layer.

    Mirrors the protected capital-protection constants from `app.config`
    without redefining them; the Simulation Engine enforces them.
    """

    execution_mode: ExecutionMode
    symbols: tuple[str, ...]
    market_data_config: MarketDataConfig
    initial_equity: Decimal
    cost_schedule: CostSchedule
    approval_source: str = SYNTHETIC_RESEARCH_POLICY
    approval_origin: ApprovalOrigin = ApprovalOrigin.RESEARCH_SYNTHETIC
    max_approval_age_minutes: int = 15
    signal_expiry_minutes: int = 15

    def __post_init__(self):  # noqa: D401 - frozen dataclass validation
        if self.execution_mode is not ExecutionMode.SHADOW_SIM:
            raise ExecutionModeError(
                "INT-001 pipeline runs only in SHADOW_SIM mode; "
                f"got {self.execution_mode!r}",
                stage="construct", symbol="<config>", run_id="<config>",
            )
        if not self.symbols or any(
            not isinstance(s, str) or not s or s.strip() != s for s in self.symbols
        ):
            raise ValueError("symbols must be non-empty unique identifiers")
        if not isinstance(self.market_data_config, MarketDataConfig):
            raise ValueError("market_data_config must be a MarketDataConfig")
        if tuple(self.market_data_config.symbols) != tuple(self.symbols):
            raise ValueError("pipeline symbols must exactly match market-data symbols")
        if self.market_data_config.price_basis != "MID":
            raise ValueError("initial INT-001 integration requires MID price basis")
        if self.market_data_config.require_m5 is not True:
            raise ValueError("initial INT-001 integration requires M5 history")
        if len(set(self.symbols)) != len(self.symbols):
            raise ValueError("duplicate symbols are not allowed")
        if not isinstance(self.initial_equity, Decimal) or not self.initial_equity.is_finite() \
                or self.initial_equity <= 0:
            raise ValueError("initial_equity must be a positive finite Decimal")
        if not isinstance(self.cost_schedule, CostSchedule):
            raise ValueError("cost_schedule required")
        if not isinstance(self.approval_origin, ApprovalOrigin):
            raise ValueError("approval_origin must be an ApprovalOrigin")
        if self.approval_origin is ApprovalOrigin.OPERATIONAL_FOUNDATION:
            raise ValueError(
                "OPERATIONAL_FOUNDATION approvals cannot be issued by the pipeline; "
                "use RESEARCH_SYNTHETIC"
            )
        for name in ("max_approval_age_minutes", "signal_expiry_minutes"):
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer")
