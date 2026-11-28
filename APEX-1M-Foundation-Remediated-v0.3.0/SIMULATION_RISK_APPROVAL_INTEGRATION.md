# Trade Simulation Engine v1.0.1 — Risk Approval Integration

**OFFLINE / SHADOW_SIM ONLY.** The simulator never approves a trade, never
imports the Foundation risk engine and never opens the Foundation database.

## 1. What is forbidden, and why

`app.risk_engine.evaluate_risk_proposal()` is an operational API. Its call graph:

```
evaluate_risk_proposal
  └─ _evaluate_risk_proposal_impl
       ├─ ApexDB / get_daily_risk_state / update_daily_equity_only   (daily lock state)
       ├─ reserve_apex_position()                                    (operational slot)
       └─ log_audit_event()                                          (append-only audit)
```

`log_audit_event()` also signs each row with the operational HMAC key. Calling
it from a hypothetical simulation would reserve the live position slot and
write audit records for trades that never happened. The simulator therefore
does not call it, and `app/simulation` has no `risk_engine` or `app.db` import.

`FoundationRiskGate` is kept only so legacy callers fail loudly:

```python
from app.simulation.risk import FoundationRiskGate, OperationalRiskGateForbidden

FoundationRiskGate(db_path=..., broker_trade_date=...)   # raises OperationalRiskGateForbidden
```

## 2. Supported path

1. In your own process (never inside the simulator), obtain a decision from
   whichever authority you are entitled to use. For operational decisions that is
   the Foundation engine with complete broker context and its own database; the
   simulator is not involved.
2. Wrap it without relabelling:

```python
from app.simulation.risk import approval_from_decision
from app.simulation.enums import ApprovalOrigin

approval = approval_from_decision(
    signal, decision,
    volume=Decimal("0.01"),
    equity=Decimal("10000"),          # simulator-basis equity the issuer saw
    account_currency="USD",
    source="FOUNDATION_RISK_ENGINE",
    approved_at=signal.evaluation_time,
    origin=ApprovalOrigin.OPERATIONAL_FOUNDATION,
)
```

`approval_from_decision` raises `ValueError` if `decision.intent_id` does not
equal `signal.signal_id`.

3. Pass `{signal.signal_id: approval}` to `TradeSimulationEngine.run()`.

For synthetic research, build the approval yourself with
`origin=ApprovalOrigin.RESEARCH_SYNTHETIC` and a source that says so (the
package's report generator uses `SYNTHETIC_RESEARCH_POLICY`). A research
approval is never described as Foundation authority, and the origin is recorded
on every trade and counted in the report.

## 3. Contract the engine enforces

| Check | Failure |
|---|---|
| `signal.signal_id == approval.signal_id == decision.intent_id` | `RISK_APPROVAL_MISMATCH` |
| Intent not already spent on an entry | `RISK_APPROVAL_MISMATCH` |
| `decision.approved is True` | `RISK_REJECTED` |
| `approved_at <= entry bar start`, age ≤ 15 min | `RISK_APPROVAL_MISMATCH` / `STALE_RISK_APPROVAL` |
| `0 < decision.risk_percent <= 0.5` | `RISK_EXCEEDS_LIMIT` |
| `approval.equity == equity at approval time == equity at entry` | `RISK_APPROVAL_EQUITY_MISMATCH` |
| `approval.account_currency == symbol account currency` | `RISK_APPROVAL_MISMATCH` |
| Volume within broker min/max and on the volume step | `INVALID_VOLUME` |
| Stop risk and minimum-lot risk within 0.5% of verified entry equity | `RISK_EXCEEDS_LIMIT` / `MIN_LOT_OVERFLOW` |

`approval.equity` is defined as
`initial_equity + realised P&L of trades closed at or before approved_at`, on
the simulator's own equity basis. If your issuer's equity differs, the approval
is rejected rather than assumed valid; there is no tolerance band and no
fallback that widens the 0.5% budget.

## 4. Guarantees

* A simulation call cannot create, update, delete or reserve an operational
  Foundation row, including `broker_audit_log`, `position_reservations`,
  `order_intents` and `daily_risk_state`.
* No `RiskApproval` is ever constructed, repaired or upgraded by the engine.
* Trade records carry `approval_source`, `approval_intent_id` and
  `approval_origin` for audit.

Tests: `tests/simulation/test_simulation_foundation_isolation.py`,
`tests/simulation/test_simulation_risk_identity.py`,
`tests/simulation/test_simulation_integration.py`.
