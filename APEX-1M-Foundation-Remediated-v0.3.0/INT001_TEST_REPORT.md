# INT-001 Test Report

**Work Order:** INT-001  
**Branch:** `feature/int001-shadow-pipeline`  
**Baseline SHA:** `344ee02`  
**Command:** `python -m pytest -q tests` (run from `APEX-1M-Foundation-Remediated-v0.3.0`)  
**Python:** 3.14.9 · **pytest:** 9.2.0  
**Execution mode:** SHADOW_SIM only

---

## 1. Full application + pipeline suite

```
770 passed, 4 skipped in 28.90s
```

Baseline (pre-INT-001, `344ee02`): 740 passed, 0 failed, 0 skipped.  
INT-001 adds 30 pipeline tests: 740 + 30 = **770 passed**; 4 skipped are pre-existing skips carried in the suite (no new skips introduced; none conceal defects).

Exit code: 0. No failures.

---

## 2. Pipeline suite alone

```
30 passed, 4 skipped in 26.59s
```

Command: `python -m pytest -q tests/pipeline`

| Test file | Result |
|---|---|
| `tests/pipeline/test_pipeline_orchestrator.py` | passed |
| `tests/pipeline/test_pipeline_determinism.py` | passed |
| `tests/pipeline/test_pipeline_foundation_isolation.py` | passed |
| `tests/pipeline/test_pipeline_execution_mode.py` | passed |
| `tests/pipeline/test_pipeline_adversarial.py` | passed |

---

## 3. Coverage mapping (INT-001 §9 test strategy)

| Layer | Coverage | Evidence |
|---|---|---|
| Unit | orchestrator state transitions, approval identity/equity matching, rejection propagation, execution-mode refusal | `test_pipeline_orchestrator.py`, `test_pipeline_execution_mode.py` |
| Integration | real Market Data → Strategy → Simulation → reporting with synthetic fixtures, no full-system mocks | `test_pipeline_orchestrator.py` (`conftest.py` uses real components) |
| Adversarial | INT-001-T02…T35 rejection matrix subset: id mismatch, stale approval, equity mismatch, metadata mismatch, unsupported symbol, research-only origin | `test_pipeline_adversarial.py` |
| Recovery | fresh engine over identical inputs = deterministic restart | `test_pipeline_determinism.py` (engine reentrancy) |
| Determinism | same replay twice → identical IDs/P&L/rejection codes/report | `test_pipeline_determinism.py` |
| DB isolation | Foundation DB snapshot before/after → zero operational mutation | `test_pipeline_foundation_isolation.py` + §5 below |
| Static | no broker dependency, no Foundation import in pipeline/simulation | `test_pipeline_foundation_isolation.py` (AST scan) |

---

## 4. Pipeline test inventory

`tests/pipeline/conftest.py` — shared real-component fixtures: `make_market_data_engine`, `make_signal`, `make_approval` (via `approval_from_decision`), `make_pipeline_config`, `run_simulation_direct`, `forward_quote_bars`. Mocks used only for isolated failure injection, never to replace the whole system.

`tests/pipeline/test_pipeline_orchestrator.py` — construction acceptance of SHADOW_SIM, refusal of LIVE_BLOCKED, NO_TRADE never reaches simulation, end-to-end constructed-signal simulation, identity chain (`signal_id == candidate_id == approval.intent_id == trade.signal_id`), `approval_source == SYNTHETIC_RESEARCH_POLICY`, `approval_origin == RESEARCH_SYNTHETIC`, UNKNOWN_SYMBOL → `DATA_REJECTED` fail-closed result, `orchestrate_symbol` convenience wrapper (`run_mode == "SHADOW_SIM"`).

`tests/pipeline/test_pipeline_determinism.py` — identical digests/final_equity/trade counts across repeated runs, rejection codes identical, different signal id → different digest, simulation engine reentrant.

`tests/pipeline/test_pipeline_foundation_isolation.py` — AST scan: zero imports of `app.risk_engine`/`app.db` in `app/pipeline` and `app/simulation`; no MT5/Metatrader imports, no `OrderSend`/`WebRequest` calls; simulation never writes Foundation state; approval origin never `OPERATIONAL_FOUNDATION`.

`tests/pipeline/test_pipeline_execution_mode.py` — `SHADOW_SIM` allowed; `PipelineConfig` rejects non-`SHADOW_SIM` with `ExecutionModeError`; orchestrator refuses live mode; no fallback to another mode.

`tests/pipeline/test_pipeline_adversarial.py` — invalid BUY geometry rejected fail-closed at `StrategySignal` construction, `decision.intent_id != signal.signal_id` rejected at approval construction, stale approval → `STALE_RISK_APPROVAL`, equity mismatch → `RISK_APPROVAL_EQUITY_MISMATCH`, metadata mismatch → `METADATA_MISMATCH`, unsupported symbol → no trade, research origin asserted, operational origin never issued.

---

## 5. Foundation DB isolation (test-level evidence)

`test_simulation_does_not_create_update_or_reserve_foundation_rows` (in `tests/simulation/test_simulation_foundation_isolation.py`): Foundation DB snapshot (digest + table counts + `daily_risk_state` rows) identical before and after simulation execution; operational risk gate raises `OperationalRiskGateForbidden`; monkeypatched `evaluate_risk_proposal` asserting it is never called.

See `INT001_DATABASE_ISOLATION_REPORT.md` for runtime DB-isolation evidence across the full pipeline.

---

## 6. Skipped tests

4 skipped in both runs (pre-existing, not introduced by INT-001; no skip conceals a defect). No tests failed.

---

## 7. Conclusion

All 770 application and pipeline tests pass with 4 pre-existing skips; 0 failures. The INT-001 pipeline suite (30 tests) passes in full. Evidence supports promotion to review; acceptance pending project lead review.
