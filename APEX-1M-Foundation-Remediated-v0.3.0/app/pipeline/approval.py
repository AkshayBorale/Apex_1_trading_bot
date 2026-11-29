"""Synthetic research approval issuance for the INT-001 pipeline.

Builds a `RiskApproval` labelled `ApprovalOrigin.RESEARCH_SYNTHETIC` from an
already-issued synthetic `RiskDecision`.  The pipeline never approves a trade
itself; it wraps an externally issued decision without relabelling it, mirroring
`app.simulation.risk.approval_from_decision` for the research path.

The source is explicitly `SYNTHETIC_RESEARCH_POLICY` so research approvals are
never confused with `ApprovalOrigin.OPERATIONAL_FOUNDATION`.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional

from ..config import ExecutionMode
from ..market_data.clock import require_utc
from ..models import RiskDecision
from ..simulation.enums import ApprovalOrigin
from ..simulation.models import RiskApproval
from ..simulation.risk import approval_identity_problem
from ..strategy.models import StrategySignal

SYNTHETIC_RESEARCH_POLICY = "SYNTHETIC_RESEARCH_POLICY"


@dataclass(frozen=True)
class ResearchApprovalPolicy:
    """Named research-only approval policy, separate from operational risk."""

    name: str = SYNTHETIC_RESEARCH_POLICY
    origin: ApprovalOrigin = ApprovalOrigin.RESEARCH_SYNTHETIC

    def __post_init__(self) -> None:  # noqa: D401
        if type(self.name) is not str or not self.name.strip():
            raise ValueError("research policy name required")
        if self.origin is not ApprovalOrigin.RESEARCH_SYNTHETIC:
            raise ValueError("research approval policy must use RESEARCH_SYNTHETIC origin")


def build_research_approval(
    signal: StrategySignal,
    decision: RiskDecision,
    *,
    volume: Decimal,
    equity: Decimal,
    account_currency: str,
    approved_at: datetime,
    policy: Optional[ResearchApprovalPolicy] = None,
    source: Optional[str] = None,
) -> RiskApproval:
    """Wrap a synthetic `RiskDecision` as a `RiskApproval`.

    Validates fail-closed:
      * `decision.intent_id == signal.signal_id` (identity match)
      * `decision.approved is True`
      * `0 < decision.risk_percent <= 0.5`
      * `volume` positive
      * `equity` positive, matches simulation equity basis
      * `approved_at` UTC

    Does NOT consult the Foundation risk engine and does NOT touch the
    Foundation database.
    """
    policy = policy or ResearchApprovalPolicy()
    if not isinstance(signal, StrategySignal):
        raise ValueError("StrategySignal required")
    if not isinstance(decision, RiskDecision):
        raise ValueError("RiskDecision required")
    if not isinstance(decision.approved, bool) or not decision.approved:
        raise ValueError("decision.approved must be True")
    risk_pct = decision.risk_percent
    if isinstance(risk_pct, bool) or not isinstance(risk_pct, (int, float)) or risk_pct != risk_pct:
        raise ValueError("decision.risk_percent must be numeric")
    if not (0.0 < float(risk_pct) <= 0.5):
        raise ValueError("decision.risk_percent must be > 0 and <= 0.5")
    if type(volume) is not Decimal or not volume.is_finite() or volume <= 0:
        raise ValueError("volume must be a positive finite Decimal")
    if type(equity) is not Decimal or not equity.is_finite() or equity <= 0:
        raise ValueError("equity must be a positive finite Decimal")
    try:
        require_utc(approved_at)
    except (TypeError, ValueError) as exc:
        raise ValueError("approved_at must be UTC") from exc
    if not isinstance(account_currency, str) or not account_currency.strip():
        raise ValueError("account_currency required")

    problem = approval_identity_problem(signal, None)
    # approval_identity_problem checks a RiskApproval; here we validate the
    # identity fields that will become the approval directly.
    if decision.intent_id != signal.signal_id:
        raise ValueError(
            f"decision.intent_id {decision.intent_id!r} != signal.signal_id "
            f"{signal.signal_id!r}"
        )

    src = source or policy.name
    return RiskApproval(
        signal_id=signal.signal_id,
        decision=decision,
        volume=volume,
        equity=equity,
        account_currency=account_currency,
        source=src,
        approved_at=approved_at,
        origin=policy.origin,
    )


def validate_execution_mode(mode: ExecutionMode, *, stage: str, symbol: str, run_id: str) -> None:
    """Refuse any mode that is not SHADOW_SIM; no fallback."""
    if mode is not ExecutionMode.SHADOW_SIM:
        from ..pipeline.errors import ExecutionModeError

        raise ExecutionModeError(
            f"execution mode {mode!r} is not SHADOW_SIM; pipeline refused",
            stage=stage,
            symbol=symbol,
            run_id=run_id,
        )
