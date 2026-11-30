# INT-001 Remediation Round 3 — Design History and Current R4 Architecture

> **Historical-design notice (2026-11-30):** This file began as the R3 design for SIM-05. Its selected Option 1 (pre-computed equity trajectory) was superseded by the R4 implementation in PR #4. Do not treat the R3 projection algorithm below as the current implementation. The current design is the engine-owned deferred approval factory described in Section 3 and in `INT001_REMEDIATION_ROUND4_REPORT.md`.

**Work Order:** INT-001 Round 3 — SIM-05 Sequential Equity Approval & Portfolio Risk Verification  
**Current implementation branch:** `remediation/int001-r3-sequential-risk-verification`  
**Current code milestone:** R4, merged by PR #4 at `8f738e9a601ea3bcd8864e4d74bbd515e8a279fa`

---

## 1. Root cause of SIM-05

The original portfolio implementation created all synthetic approvals with the same initial equity. The simulation engine, however, validates the approval against the equity at the actual signal-entry instant. After an earlier trade closes, realised P&L changes the portfolio equity, so a later approval carrying the original equity is rejected with `RISK_APPROVAL_EQUITY_MISMATCH`.

The underlying invariant remains unchanged: an approval must match the engine's actual entry timestamp and entry equity. R4 changes when the synthetic approval is materialized; it does not weaken that invariant.

## 2. R3 design options — historical record

The original design considered four approaches:

| Option | Description | Historical status |
|---|---|---|
| 1. Pre-compute equity trajectory | Dry-run the portfolio to estimate equity at each entry, then pre-build approvals | **SUPERSEDED by R4; not current architecture** |
| 2. Deferred approval generation | Materialize approvals inside the simulation engine using its current equity | **Implemented in R4**, with a constrained factory callback |
| 3. Equity trajectory in approval | Carry initial equity plus expected deltas in each approval | Not selected |
| 4. Two-phase approval | Pre-approve, then update equity in a second phase | Not selected |

R3 selected Option 1 at the time. That choice was subsequently replaced because a second orchestrator-owned trade resolver and cost projection would duplicate logic already owned by `TradeSimulationEngine`, creating two sources of truth for sequential portfolio state.

## 3. Current architecture — R4 engine-owned deferred approval

### 3.1 Simulation engine is the sole portfolio ledger

`TradeSimulationEngine.run()` accepts an optional approval factory with the contract:

```python
Callable[[StrategySignal, datetime, Decimal], RiskApproval]
```

The engine:
1. Orders signals deterministically by `(evaluation_time, signal_id)`.
2. Applies its portfolio gates before requesting an approval.
3. Determines the actual entry timestamp and current realised equity from its own sequential ledger.
4. Invokes the factory with the signal, actual entry time, and engine-computed entry equity.
5. Validates the returned approval using the existing identity, origin, timestamp, and equity checks.

Factory-issued approvals must be `RiskApproval` objects with `ApprovalOrigin.RESEARCH_SYNTHETIC`. A factory exception becomes a visible signal-level `RISK_APPROVAL_UNAVAILABLE` rejection. Invalid return types and operational-origin approvals are rejected. Existing externally supplied approval mappings remain supported for callers that do not use the factory.

### 3.2 Orchestrator responsibility

`PipelineOrchestrator.run_portfolio()` evaluates symbols, collects eligible signals/bars/metadata, and submits the portfolio to one shared simulation-engine call. Its factory delegates to `_build_approval()` using the entry time and equity supplied by the engine. The orchestrator does not calculate a shadow equity trajectory and does not resolve trades independently.

For a single-symbol `run()`, approval construction remains in the orchestrator's typed pipeline flow. If `build_research_approval()` fails, `_build_approval()` wraps the cause in `SyntheticApprovalRejectionError`; the caller returns an explicit approval-rejected result rather than silently proceeding.

## 4. Implementation and regression coverage

The current implementation and R4 evidence are recorded in `INT001_REMEDIATION_ROUND4_REPORT.md`. The R4 regression suite verifies:
- Sequential approvals receive the actual engine entry timestamp and equity.
- Later approvals carry forward prior realised net P&L.
- Approval-factory exceptions are isolated to the affected signal.
- Invalid factory return types and operational approval origins are rejected.
- Stale signals and signals rejected by portfolio gates do not invoke the factory.

R5 adds direct coverage of the real `_build_approval()` exception wrapper in both portfolio and single-symbol flows by forcing `build_research_approval()` itself to raise. This protects the typed `SyntheticApprovalRejectionError` path from import/name-resolution regressions.

## 5. Safety and scope

- SHADOW_SIM/offline simulation only.
- No MT5/XM connectivity, broker communication, `OrderSend`, `WebRequest`, order submission, or live execution.
- No Foundation risk-engine or database integration.
- No VPS, systemd, firewall, or Chrony changes.
- SIM-05 timestamp/equity validation remains enforced by the simulation engine.
- Synthetic metadata and P&L are not broker-faithful and do not establish strategy profitability.

G1 remains BLOCKED. Phase 2.3 and live execution remain NOT AUTHORIZED. Final INT-001 acceptance remains pending its separate acceptance gates.

## 6. Historical R3 implementation checklist

The following checklist belonged to the superseded Option 1 plan and is retained only as historical context; it is not a current acceptance checklist:
- [x] Equity-trajectory projection was prototyped in R3.
- [x] R4 removed the duplicate orchestrator projection and transferred sequential approval timing/equity ownership to the engine.
- [x] R4 regression and CI evidence are recorded in `INT001_REMEDIATION_ROUND4_REPORT.md`.
