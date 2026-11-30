# INT-001 Implementation Design

**Work Order:** INT-001  
**Branch:** `feature/int001-shadow-pipeline`  
**Baseline SHA:** `344ee02` (from `feature/market-data-engine-v1.0.0`)  
**Phase:** 2 — Orchestration design (INT-001 §15)

Minimal design. New package `app/pipeline/` only. No component APIs altered. No new database. No Foundation calls.

---

## 1. Component Diagram

```
                     (replay bounds, explicit UTC time)
SYNTHETIC/HISTORICAL MARKET DATA
                │
                ▼
   ┌─────────────────────────────┐
   │  app.market_data            │
   │  MarketDataEngine           │── snapshot_at_replay_time(symbol, t)
   │  HistoricalReplay           │── quality, spread, metadata_version
   │  SymbolMetadata             │── strategy_eligible, m1/m5 candles
   └─────────────────────────────┘
                │ validated MarketSnapshot
                ▼
   ┌─────────────────────────────┐
   │  app.pipeline.orchestrator  │── PipelineOrchestrator.run(symbol, ...)
   │  (NEW — thin orchestration) │   • reject invalid snapshot → DATA_REJECTED
   │                             │   • StrategyEngine.evaluate_symbol(...)
   │                             │   • build RiskApproval (RESEARCH_SYNTHETIC)
   │                             │   • TradeSimulationEngine.run(...)
   └─────────────────────────────┘
                │ StrategySignal (SELECTED) + RiskApproval
                ▼
   ┌─────────────────────────────┐
   │  app.strategy               │── evaluate_symbol(snapshot, m1, m5)
   │  StrategyEngine             │   → ScanResult (candidates, signals)
   └─────────────────────────────┘
                │
                ▼ (approval issuance, identity matched)
   ┌─────────────────────────────┐
   │  app.pipeline.approval      │── build_risk_approval(signal, equity, ...)
   │  (NEW)                      │   origin=RESEARCH_SYNTHETIC
   └─────────────────────────────┘
                │ RiskApproval
                ▼
   ┌─────────────────────────────┐
   │  app.simulation             │── TradeSimulationEngine.run(...)
   │  TradeSimulationEngine      │   → SimulationResult (trades, rejections)
   └─────────────────────────────┘
                │
                ▼
   ┌─────────────────────────────┐
   │  app.pipeline.models        │── PipelineResult (immutable, typed)
   │  app.simulation.reporting   │── summarize / render_markdown / write_json
   └─────────────────────────────┘
                │
                ▼
        STRUCTURED PIPELINE REPORT (labeled SYNTHETIC / HYPOTHETICAL)
```

## 2. Sequence Diagram (one symbol, one evaluation instant)

```
Orchestrator          MarketData      StrategyEngine      Simulation
Engine                Engine                                                        Engine
   │                    │                   │                   │
   │── snapshot_at_replay_time(symbol,t) ─┐                   │
   │◀── MarketSnapshot (HEALTHY, eligible) │                   │
   │                                        │                   │
   │── evaluate_symbol(snap, m1_series, m5)─┤                   │
   │                                        │                   │
   │◀── ScanResult (SELECTED signal)       │                   │
   │                                        │                   │
   │── build_risk_approval(signal, equity)─┐                   │
   │◀── RiskApproval (RESEARCH_SYNTHETIC) │                   │
   │                                        │                   │
   │── run(signals, bars, metadata,         │                   │
   │     approvals, equity, cost_sched) ───┼───────────────────┤
   │                                        │                   │
   │◀── SimulationResult (trades, rej.)   │                   │
   │                                        │                   │
   │── summarize(result)                   │                   │
   │◀── report dict / markdown             │                   │
   │                                        │                   │
   │── return PipelineResult               │                   │
```

## 3. Pipeline Lifecycle & State Transitions

```
RECEIVED
   │ input validated (symbol, equity, config, SHADOW_SIM mode)
   ▼
DATA_VALIDATED   ←── snapshot acquired, quality HEALTHY, strategy_eligible
   │ (if snapshot invalid → DATA_REJECTED, terminal for this instant)
   ▼
STRATEGY_EVALUATED ←── StrategyEngine.evaluate_symbol called
   │ (if NO_TRADE → NO_TRADE, terminal valid outcome; no approval/simulation)
   │ (if signal invalid → strategy rejection recorded)
   ▼
SIGNAL_GENERATED  ←── SELECTED StrategySignal preserved (identity/provenance)
   │ (if approval fails → APPROVAL_REJECTED, terminal)
   ▼
APPROVED_FOR_RESEARCH_SIMULATION  ←── RiskApproval issued (RESEARCH_SYNTHETIC)
   │ (if simulation rejects → SIMULATION_REJECTED, terminal)
   ▼
SIMULATION_COMPLETED ←── SimulationResult collected
   │
   ▼
OUTCOME_RECORDED  ←── PipelineResult assembled (traceable chain)
   │ (any uncaught failure → FAILED, explicit error; never silent success)
```

## 4. Error-Handling Policy

| Stage | Error kind | Behavior |
|---|---|---|
| Input | `InvalidInputError` | raise; no fallback |
| Market data | `MarketDataRejectionError` | record reason+source+symbol+run id; `DATA_REJECTED`; do not call Strategy |
| Strategy | `StrategyRejectionError` | record reason; `STRATEGY_EVALUATED`/`NO_TRADE`; no approval |
| No-trade | `NoTradeDecision` (valid) | report reason + diagnostics; terminal valid outcome |
| Approval | `SyntheticApprovalRejectionError` | record reason; `APPROVAL_REJECTED`; no simulation |
| Simulation | `SimulationRejectionError` | record reason; `SIMULATION_REJECTED` |
| Persistence | `PersistenceFailureError` | fail closed; no false success |
| Reporting | `ReportingFailureError` | explicit reporting failure |
| Internal | `InternalError` | propagate; never convert to no-trade |

Every failure preserves original cause, stage, symbol, run identity. No downstream submission after upstream failure. Fail closed for trade-eligibility uncertainty.

## 5. Dependency Ownership

| Dependency | Owner | Orchestrator treats as |
|---|---|---|
| `MarketDataEngine` | Market Data | injected, read-only |
| `StrategyEngine` | Strategy | injected, read-only |
| `TradeSimulationEngine` | Simulation | injected, read-only |
| `SymbolMetadata` | Market Data | passed to Simulation unchanged |
| `RiskApproval` | orchestrator builds (synthetic) | origin `RESEARCH_SYNTHETIC` only |
| Foundation DB / risk_engine | Foundation | NOT imported; NOT called |
| Database writes | none in orchestrator | no new tables, no schema change |

## 6. Persistence Decisions

- **No new database tables.** Orchestrator holds results in memory only.
- **No Foundation schema change.** Simulation does not write to `app/db.py` tables.
- **Restart:** fresh `PipelineOrchestrator.run()` over identical inputs = deterministic restart (§10.3). No checkpoint/cross-DB transaction in this work order.
- Evidence traceability via `PipelineResult` identity chain (signal_id → approval_id → trade_id → report_digest), not via new persistence.

## 7. Determinism Design

- All prices Decimal; no float in decision paths.
- Evaluation time supplied by replay clock; no `datetime.now()` in decision/replay paths.
- Signal/approval/trade IDs are SHA-256 digests of deterministic identity fields (component-provided).
- Signals sorted by `(evaluation_time, signal_id)` before simulation (Simulation Engine does this internally).
- Identical inputs → identical `SimulationResult.digest()` and report content (excluding documented nondeterministic metadata).

## 8. Safety Boundaries

- `PipelineConfig.execution_mode == ExecutionMode.SHADOW_SIM` enforced at run time; `LIVE`/unsupported → explicit refusal, no fallback.
- `app/pipeline/` contains zero imports of `app.risk_engine` or `app.db`.
- Zero broker/MT5/XM/network/order-submission code.
- `OPERATIONAL_FOUNDATION` never issued by orchestrator.
- `SYNTHETIC_RESEARCH_POLICY` source label on every synthetic approval; recorded on trades and in report.

## 9. Test Strategy

| Layer | Coverage |
|---|---|
| Unit | orchestrator state transitions, approval identity/equity matching, rejection propagation, execution-mode refusal |
| Integration | real Market Data → Strategy → Simulation → reporting with synthetic fixtures (no full-system mocks) |
| Adversarial | INT-001-T02…T35 rejection matrix (missing M1/M5, incomplete/stale/future snapshot, metadata mismatch, no-trade, invalid signal, ID mismatch, duplicate, consumed/stale/equity-mismatch approval, bad SL/TP, invalid volume, cost once, stop/gap, unsupported symbol, LIVE mode refusal, Foundation API access forbidden) |
| Recovery | interrupted replay → safe restart or explicit refusal (fresh engine over identical inputs) |
| Determinism | same replay twice → identical IDs/P&L/rejection codes/report |
| DB isolation | Foundation DB snapshot before/after → zero operational mutation |
| Static | no broker dependency, no Foundation import in pipeline/simulation, no weakened live-execution restriction |

## 10. Files Expected to Change

New: `app/pipeline/{__init__,orchestrator,models,errors,config,approval}.py`  
New: `tests/pipeline/test_*.py`  
New docs: `INT001_IMPLEMENTATION_REPORT.md`, `INT001_TEST_REPORT.md`, `INT001_STATIC_AUDIT_REPORT.md`, `INT001_REPLAY_DETERMINISM_REPORT.md`, `INT001_DATABASE_ISOLATION_REPORT.md`, `CHANGELOG.md` update  
Protected (unchanged): `app/db.py`, `app/risk_engine.py`, `app/config.py`, `app/models.py`, `app/symbol_validator.py`, `app/market_data/*`, `app/strategy/*`, `app/simulation/*`

## 11. Open Questions / Limitations

- Symbol metadata for XAUUSD/BTCUSD/ETHUSD must come from configured `SymbolMetadata`; no broker economics assumed (blocker B-3/B-4 in MASTER_BLOCKER_REGISTER remain open — outside INT-001 scope).
- Commission/swap/slippage are `UNAVAILABLE` in base config; fully-adjusted tier absent (SIMULATION_LIMITATIONS.md #3) — disclosed, not worked around.
- Replay uses UTC calendar day for daily limits (no broker calendar offline) — disclosed limitation.

Design is complete and minimal. Proceed to Phase 3 implementation.


---

## 12. Current implementation architecture note — R4/R6

This document's original diagram and Phase 2 sequence are historical design artifacts. They do not describe the current approval-issuance ownership.

The current implementation is the R4 engine-owned deferred approval factory:
- `TradeSimulationEngine.run()` owns the shared sequential portfolio ledger and invokes the optional approval factory only after its portfolio gates.
- The factory receives the actual entry timestamp and engine-computed equity.
- The orchestrator's factory issues only `RESEARCH_SYNTHETIC` approvals.
- Factory output type, origin, identity, timestamp and equity are validated by the simulation engine.
- Factory failures are recorded as signal-level rejections.

R6 additionally preserves each symbol's actual terminal pipeline outcome (including `NO_TRADE` and pre-simulation rejections) and prevents a simulation with zero trades from being reported as `SIMULATION_COMPLETED`. See `INT001_REMEDIATION_ROUND6_REPORT.md` for the corrective implementation and verification record.

All changes remain SHADOW_SIM/offline-only. G1 remains BLOCKED; Phase 2.3 remains NOT AUTHORIZED.
