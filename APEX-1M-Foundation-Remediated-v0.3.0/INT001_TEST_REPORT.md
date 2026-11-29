# INT-001 Test Report

**Work Order:** INT-001  
**Branch:** `remediation/int001-p1-portfolio-risk` (remediation of commit `116835e` on `feature/int001-shadow-pipeline`)  
**Initial implementation commit:** `116835e076b53018630b34b2a1fcb0` — `feat(pipeline): integrate end-to-end SHADOW_SIM workflow`  
**Baseline SHA:** `344ee02`  
**Command:** `python -m pytest -q tests` (run from `APEX-1M-Foundation-Remediated-v0.3.0`)  
**Python:** 3.14.9 · **pytest:** 9.2.0  
**Execution mode:** SHADOW_SIM only

---

## 1. Full application + pipeline suite

```
779 passed, 1 skipped in 58.91s
```

Baseline (pre-INT-001, `344ee02`): 740 passed, 0 failed, 0 skipped.  
INT-001 adds 39 pipeline tests (30 original + 9 remediation): 740 + 39 = **779 passed**; 1 skipped.

Exit code: 0. No failures.

---

## 2. Skip accounting (corrected)

The earlier report incorrectly described 4 skips as "pre-existing." Those skips were introduced by INT-001's `tests/pipeline/test_pipeline_adversarial.py` because the synthetic engine data (1200 ticks = 20 minutes) did not cover forward bars after `EVAL_TIME = BASE_TIME + 30min`.

Remediation increased the engine data to 3600 ticks (60 minutes), so 3 of the 4 previously-skipped tests now execute. The remaining skip is legitimate and retained:

| Test | Skip reason |
|---|---|
| `tests/pipeline/test_pipeline_adversarial.py::test_unsupported_symbol_rejected_independently` | No market data exists for the `UNKNOWN` symbol, so `forward_quote_bars` returns no bars and the test skips. |

This skip was **not** removed to improve the pass count; it reflects a genuine data limitation for an unsupported symbol.

---

## 3. Pipeline suite alone

```
39 passed, 1 skipped
```

Command: `python -m pytest -q tests/pipeline`

| Test file | Result |
|---|---|
| `tests/pipeline/test_pipeline_orchestrator.py` | passed (incl. new `TestPositiveEndToEnd`) |
| `tests/pipeline/test_pipeline_determinism.py` | passed |
| `tests/pipeline/test_pipeline_foundation_isolation.py` | passed |
| `tests/pipeline/test_pipeline_execution_mode.py` | passed |
| `tests/pipeline/test_pipeline_adversarial.py` | passed (3 of 4 formerly-skipped tests now execute) |
| `tests/pipeline/test_pipeline_portfolio.py` | passed (new: `TestPortfolioSharedRiskLedger`, `TestRunPortfolio`) |

---

## 4. Coverage mapping (INT-001 §9 test strategy)

| Layer | Coverage | Evidence |
|---|---|---|
| Unit | orchestrator state transitions, approval identity/equity matching, rejection propagation, execution-mode refusal | `test_pipeline_orchestrator.py`, `test_pipeline_execution_mode.py` |
| Integration | real Market Data → Strategy → Simulation → reporting with synthetic fixtures, no full-system mocks | `test_pipeline_orchestrator.py` (incl. `TestPositiveEndToEnd`: genuine SELECTED through real `StrategyEngine.evaluate_engine_snapshot`) |
| Adversarial | INT-001-T02…T35 rejection matrix subset | `test_pipeline_adversarial.py` |
| Recovery | fresh engine over identical inputs = deterministic restart | `test_pipeline_determinism.py` (engine reentrancy) |
| Determinism | same replay twice → identical IDs/P&L/rejection codes/report | `test_pipeline_determinism.py` |
| DB isolation | Foundation DB snapshot before/after → zero operational mutation | `test_pipeline_foundation_isolation.py` |
| Static | no broker dependency, no Foundation import in pipeline/simulation | `test_pipeline_foundation_isolation.py` (AST scan) |
| Portfolio | shared risk ledger across symbols in one `TradeSimulationEngine.run()` | `test_pipeline_portfolio.py` (`TestPortfolioSharedRiskLedger`) |

---

## 5. Pipeline test inventory

`tests/pipeline/conftest.py` — shared real-component fixtures plus `make_trend_market_data_engine()` (deterministic zigzag trend with pullback, enough M1/M5 history + forward bars, tick at eval time for HEALTHY snapshot) and `make_trend_signal()`.

`tests/pipeline/test_pipeline_orchestrator.py` — construction acceptance of SHADOW_SIM, refusal of LIVE_BLOCKED, NO_TRADE never reaches simulation, end-to-end constructed-signal simulation, identity chain (`signal_id == candidate_id == approval.intent_id == trade.signal_id`), `approval_source == SYNTHETIC_RESEARCH_POLICY`, `approval_origin == RESEARCH_SYNTHETIC`, UNKNOWN_SYMBOL → `DATA_REJECTED` fail-closed result, `orchestrate_symbol` convenience wrapper (`run_mode == "SHADOW_SIM"`), plus `TestPositiveEndToEnd` (real positive end-to-end through `PipelineOrchestrator.run()`: SELECTED signal, RESEARCH_SYNTHETIC approval, ≥1 terminal trade, identity chain, structured report).

`tests/pipeline/test_pipeline_determinism.py` — identical digests/final_equity/trade counts across repeated runs, rejection codes identical, different signal id → different digest, simulation engine reentrant.

`tests/pipeline/test_pipeline_foundation_isolation.py` — AST scan: zero imports of `app.risk_engine`/`app.db` in `app/pipeline` and `app/simulation`; no MT5/Metatrader imports, no `OrderSend`/`WebRequest` calls; simulation never writes Foundation state; approval origin never `OPERATIONAL_FOUNDATION`.

`tests/pipeline/test_pipeline_execution_mode.py` — `SHADOW_SIM` allowed; `PipelineConfig` rejects non-`SHADOW_SIM` with `ExecutionModeError`; orchestrator refuses live mode; no fallback to another mode.

`tests/pipeline/test_pipeline_adversarial.py` — invalid BUY geometry rejected fail-closed at `StrategySignal` construction, `decision.intent_id != signal.signal_id` rejected at approval construction, stale approval → `STALE_RISK_APPROVAL`, equity mismatch → `RISK_APPROVAL_EQUITY_MISMATCH`, metadata mismatch → `METADATA_MISMATCH`, unsupported symbol → no trade, research origin asserted, operational origin never issued.

`tests/pipeline/test_pipeline_portfolio.py` — portfolio-wide risk state: two simultaneous eligible signals open only one position (MAX_CONCURRENT_POSITIONS=1), daily trade cap shared across symbols (not all 6 execute in one day), symbol ordering does not change risk outcomes, `run_portfolio()` submits all signals to a single shared `run()` call.

---

## 6. Foundation DB isolation (test-level evidence)

`test_simulation_does_not_create_update_or_reserve_foundation_rows` (in `tests/simulation/test_simulation_foundation_isolation.py`): Foundation DB snapshot identical before and after simulation execution; operational risk gate raises `OperationalRiskGateForbidden`; monkeypatched `evaluate_risk_proposal` never called.

See `INT001_DATABASE_ISOLATION_REPORT.md` for runtime DB-isolation evidence across the full pipeline.

---

## 7. Skipped tests

1 skipped: `test_unsupported_symbol_rejected_independently` (no market data for `UNKNOWN`). No skip conceals a defect. No tests failed.

---

## 8. Conclusion

All 779 application and pipeline tests pass with 1 legitimate skip; 0 failures. The INT-001 pipeline suite (39 tests) passes in full, including the new positive end-to-end and portfolio risk tests. Evidence supports promotion to review; acceptance pending project lead review.
