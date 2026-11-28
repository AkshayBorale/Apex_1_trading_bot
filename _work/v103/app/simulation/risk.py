"""Risk-approval boundary for the offline Trade Simulation Engine (v1.0.1).

The simulator never approves a trade and never calls the operational Foundation
risk engine.  `evaluate_risk_proposal` persists audit rows and reserves the
operational position slot in the Foundation database, so invoking it from a
hypothetical simulation would mutate production state.

Instead the caller must supply an already-issued `RiskApproval`:

* `ApprovalOrigin.OPERATIONAL_FOUNDATION` — a decision the caller obtained from
  the operational risk engine in its own process, outside the simulator;
* `ApprovalOrigin.RESEARCH_SYNTHETIC` — an explicitly labelled research policy
  used for synthetic tests and reports.  It is not Foundation authority.

`FoundationRiskGate` is retained only to fail closed with an explanatory error
for legacy callers; it cannot reach the Foundation risk engine or database.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from ..models import RiskDecision
from ..strategy.models import StrategySignal
from .enums import ApprovalOrigin
from .models import MissingApprovalOrigin, RiskApproval

_MESSAGE = (
    "FoundationRiskGate is disabled in the Trade Simulation Engine: "
    "evaluate_risk_proposal reserves the operational position slot and writes "
    "Foundation audit rows. Supply an externally issued RiskApproval instead."
)


class OperationalRiskGateForbidden(RuntimeError):
    """Raised when a caller tries to reach the operational risk gate."""


class FoundationRiskGate:
    """Disabled legacy adapter; it never touches the Foundation risk engine."""

    def __init__(self, **_foundation_context: object):
        raise OperationalRiskGateForbidden(_MESSAGE)

    def decide(self, *_args: object, **_kwargs: object) -> RiskDecision:  # pragma: no cover
        raise OperationalRiskGateForbidden(_MESSAGE)


def approval_identity_problem(signal: StrategySignal,
                              approval: object) -> Optional[str]:
    """Return a fail-closed reason when the three identities do not agree.

    `StrategySignal.signal_id`, `RiskApproval.signal_id` and
    `RiskApproval.decision.intent_id` must be the same value.  A mismatched or
    malformed approval is rejected before any simulated entry.
    """
    if not isinstance(approval, RiskApproval):
        return "approval is not a RiskApproval"
    if approval.signal_id != signal.signal_id:
        return (f"approval.signal_id {approval.signal_id!r} != "
                f"signal.signal_id {signal.signal_id!r}")
    intent = approval.decision.intent_id
    if not isinstance(intent, str) or not intent:
        return "approval decision.intent_id is empty"
    if intent != signal.signal_id:
        return (f"decision.intent_id {intent!r} != "
                f"signal.signal_id {signal.signal_id!r}")
    return None


def approval_from_decision(signal: StrategySignal, decision: RiskDecision, *,
                           volume, equity, account_currency, source: str,
                           approved_at: datetime,
                           origin: ApprovalOrigin) -> RiskApproval:
    """Wrap an already-issued decision without changing its verdict.

    The decision intent must already name this signal; the wrapper cannot
    re-label a decision for a different signal.  ``origin`` is required and is
    never defaulted to operational authority: the caller must explicitly state
    OPERATIONAL_FOUNDATION or RESEARCH_SYNTHETIC.
    """
    if not isinstance(decision, RiskDecision):
        raise ValueError("RiskDecision required")
    if decision.intent_id != signal.signal_id:
        raise ValueError("decision.intent_id does not match signal.signal_id")
    if origin is None:
        raise MissingApprovalOrigin(
            "approval origin is required; provide "
            "OPERATIONAL_FOUNDATION or RESEARCH_SYNTHETIC explicitly")
    return RiskApproval(
        signal_id=signal.signal_id,
        decision=decision,
        volume=volume,
        equity=equity,
        account_currency=account_currency,
        source=source,
        approved_at=approved_at,
        origin=origin,
    )


__all__ = [
    "FoundationRiskGate", "OperationalRiskGateForbidden",
    "approval_from_decision", "approval_identity_problem",
]
