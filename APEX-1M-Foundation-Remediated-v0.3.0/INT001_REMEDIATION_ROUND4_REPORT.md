# INT-001 Remediation Round 4 — Engine-Owned Sequential Portfolio Approvals

**Work Order:** INT-001 — End-to-End Product Integration  
**PR:** [#4 — INT001 R4: use engine-owned sequential portfolio approvals](https://github.com/AkshayBorale/Apex_1_trading_bot/pull/4)  
**PR head:** `01b52583c5c739597cae7d95c2e5fdc8cc33d303`  
**Merge commit:** `8f738e9a601ea3bcd8864e4d74bbd515e8a279fa`  
**Base branch:** `remediation/int001-r3-sequential-risk-verification`  
**Merged:** 2026-11-30 16:14:03 UTC  
**Execution mode:** SHADOW_SIM only  
**Status:** R4 code remediation merged; end-to-end project acceptance remains pending.

---

## 1. Why R4 was required

R3 attempted to correct SIM-05 by maintaining a second, orchestrator-owned dry-run equity projection. That duplicated trade-resolution and cost logic already owned by `TradeSimulationEngine`. It could drift from the real engine and created two sources of truth for sequential portfolio state.

R4 removes that duplicate implementation. The simulation engine is now the single owner of sequential position, equity, trade-cap, drawdown-lock, and loss-streak state during a portfolio run.

This report supersedes the R3 report's proposed pre-computed equity-trajectory implementation as the current architecture. R3 remains a historical record of the earlier remediation attempt.

## 2. Implemented design

### Engine-owned approval factory

`TradeSimulationEngine.run()` accepts an optional approval factory with the contract:

```python
Callable[[StrategySignal, datetime, Decimal], RiskApproval]
```

The engine computes the actual entry timestamp and entry equity from its own ledger. It invokes the factory only after the signal has passed the relevant portfolio gates. The factory-created approval is then checked by the existing approval validation path.

Factory-issued approvals:
- Must be `RiskApproval` instances.
- Must use `ApprovalOrigin.RESEARCH_SYNTHETIC`.
- Must preserve signal/approval/intent identity checks.
- Must match the engine's entry time and entry equity through the existing SIM-05 checks.
- Fail closed: factory exceptions become a visible `RISK_APPROVAL_UNAVAILABLE` rejection for that signal; an invalid return type or operational origin is rejected.

The existing externally supplied approval mapping remains available for non-factory callers. The factory is specifically for synthetic offline research approvals.

### Orchestrator ownership

`PipelineOrchestrator.run_portfolio()` now:
1. Evaluates each configured symbol at its requested evaluation time.
2. Collects eligible signals, forward bars, and metadata.
3. Submits the complete portfolio to one `TradeSimulationEngine.run()` invocation.
4. Supplies an approval factory that creates only `RESEARCH_SYNTHETIC` approvals using the engine-provided entry time and equity.
5. Maps the shared simulation result back to per-symbol `PipelineResult` objects and reports.

The removed `_project_equity_trajectory()` and `_compute_equity_at()` helpers are no longer used. No second trade resolver or shadow risk ledger remains in the orchestrator.

## 3. Regression evidence

The new `tests/pipeline/test_portfolio_sequential_approval_issuance.py` verifies:
- Two sequential portfolio trades can execute.
- Each approval's `approved_at` matches the actual trade entry time.
- Each approval's equity matches the engine-provided entry equity.
- The second approval reflects the first trade's realised net P&L.
- Approval-factory exceptions are recorded as signal-level rejections without aborting the entire portfolio replay.
- Invalid factory return types are rejected.
- Stale signals are rejected before the factory is called.
- The factory cannot issue `OPERATIONAL_FOUNDATION` approvals.

Existing portfolio tests continue to cover shared position limits, deterministic ordering, daily trade limits, cooldown behavior, and shared reporting.

## 4. Verified CI — PR #4, run #175

[GitHub Actions run #175](https://github.com/AkshayBorale/Apex_1_trading_bot/actions/runs/46451914806)

| Check | Result |
|---|---:|
| Canonical application suite | **793 passed, 1 skipped** |
| Evidence-interface v1.0.1 suite | **134 passed** |
| Python compilation | PASS |
| Static offline boundary / migration call-graph audit | PASS — 86 application modules parsed |
| Mutation regression | **21/21 targeted mutations detected** |
| Offline-tests job | SUCCESS |
| Release-candidate job | SKIPPED |

The single application-suite skip is retained and documented as an unsupported-symbol fixture with no market data. It was not hidden or removed to inflate the pass count.

## 5. Safety boundaries

R4 changes simulation orchestration only. It does not add:
- MT5/XM connectivity or broker communication.
- `OrderSend`, `WebRequest`, or order submission.
- Live execution or a live-mode fallback.
- VPS, systemd, firewall, or Chrony changes.
- Foundation risk-engine or database integration.

The pipeline remains SHADOW_SIM-only and uses synthetic research approvals. This is not a production risk approval and does not establish broker-faithful trading economics.

## 6. Remaining limitations and acceptance gates

- Synthetic XAUUSD/BTCUSD/ETHUSD metadata and P&L are not broker-faithful.
- Commission, swap, and slippage remain unavailable in the base configuration; a fully adjusted cost tier is not established.
- The daily drawdown lock remains defense-in-depth: with 0.5% risk per trade, the three-loss cooldown can intervene at approximately 1.5% before the 2.0% daily drawdown limit.
- Historical strategy profitability and robustness have not been established by these integration tests.
- Actual XM demo validation for 4–8 weeks has not started.
- G1 remains BLOCKED and Phase 2.3 remains NOT AUTHORIZED.

R4 is a successful code remediation with green CI. It is not, by itself, final INT-001 acceptance, strategy validation, or production authorization.

## 7. Repository checkpoint

- PR #4 is merged into `remediation/int001-r3-sequential-risk-verification`.
- The resulting branch head is merge commit `8f738e9a601ea3bcd8864e4d74bbd515e8a279fa`.
- This documentation reconciliation is isolated on `docs/int001-r4-engine-owned-approval-evidence`.
- PR #1 (F-4/F-7) is a separate workstream and remains open; its current status is tracked in its own PR.
