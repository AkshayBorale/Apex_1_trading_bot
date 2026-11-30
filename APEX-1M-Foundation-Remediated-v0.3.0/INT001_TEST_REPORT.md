# INT-001 Test Report

**Work Order:** INT-001  
**Branch:** `remediation/int001-p2-portfolio-verification` (remediation of commit `e4afeb9` on `feature/int001-shadow-pipeline`)  
**Initial implementation commit:** `116835e076b53018630b34b2a1fcb0` — `feat(pipeline): integrate end-to-end SHADOW_SIM workflow`  
**Round 1 remediation commit:** `e4afeb987ac72478f202d4ca3f1a2c96081523fa` — `feat(pipeline): P1 end-to-end test and portfolio-wide risk state`  
**Baseline SHA:** `344ee02`  
**Command:** `python -m pytest -q tests` (run from `APEX-1M-Foundation-Remediated-v0.3.0`)  
**Python:** 3.14.9 · **pytest:** 9.2.0  
**Execution mode:** SHADOW_SIM only

---

## 1. Full application + pipeline suite

```
786 passed, 1 skipped in 58.44s
```

Baseline (pre-INT-001, `344ee02`): 740 passed, 0 failed, 0 skipped.  
INT-001 adds 46 pipeline tests (30 original + 9 Round 1 remediation + 7 Round 2 portfolio verification): 740 + 46 = **786 passed**; 1 skipped.

Exit code: 0. No failures.

---

## 2. Skip accounting (Corrected)

The earlier report incorrectly described 4 skips as "pre-existing." Those skips were introduced by INT-001's `tests/pipeline/test_pipeline_adversarial.py` because the synthetic engine data (1200 ticks = 20 minutes) did not cover forward bars after `EVAL_TIME = BASE_TIME + 30min`.

Remediation Round 1 increased the engine data to 3600 ticks (60 minutes), so 3 of the 4 previously-skipped tests now execute. The remaining skip is legitimate and retained:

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
| `tests/pipeline/test_pipeline_orchestrator.py` | passed (incl. `TestPositiveEndToEnd`) |
| `tests/pipeline/test_pipeline_determinism.py` | passed |
| `tests/pipeline/test_pipeline_foundation_isolation.py` | passed |
| `tests/pipeline/test_pipeline_execution_mode.py` | passed |
| `tests/pipeline/test_pipeline_adversarial.py` | passed (3 of 4 formerly-skipped tests now execute) |
| `tests/pipeline/test_pipeline_portfolio.py` | passed |
| `tests/pipeline/test_pipeline_portfolio_verification.py` | passed (new: `TestRunPortfolioReal`, `TestPortfolioConstraintsDocumentation`) |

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
| Portfolio | shared risk ledger across symbols in one `TradeSimulationEngine.run()` | `test_pipeline_portfolio.py`, `test_pipeline_portfolio_verification.py` |

---

## 5. Pipeline test inventory

`tests/pipeline/conftest.py` — shared real-component fixtures plus `make_trend_market_data_engine()`, `make_multi_symbol_trend_engine()`, `make_strategy_engine_with_symbols()`, `make_multi_symbol_pipeline_config()`.

`tests/pipeline/test_pipeline_orchestrator.py` — construction acceptance of SHADOW_SIM, refusal of LIVE_BLOCKED, NO_TRADE never reaches simulation, end-to-end constructed-signal simulation, identity chain, UNKNOWN_SYMBOL → DATA_REJECTED, `orchestrate_symbol` convenience wrapper, `TestPositiveEndToEnd` (real positive end-to-end through `PipelineOrchestrator.run()`: SELECTED signal, RESEARCH_SYNTHETIC approval, ≥1 terminal trade, identity chain, structured report).

`tests/pipeline/test_pipeline_determinism.py` — identical digests/final_equity/trade counts across repeated runs, rejection codes identical, different signal id → different digest, simulation engine reentrant.

`tests/pipeline/test_pipeline_foundation_isolation.py` — AST scan: zero imports of `app.risk_engine`/`app.db` in `app/pipeline` and `app/simulation`; no MT5/Metatrader imports, no `OrderSend`/`WebRequest` calls; simulation never writes Foundation state; approval origin never `OPERATIONAL_FOUNDATION`.

`tests/pipeline/test_pipeline_execution_mode.py` — `SHADOW_SIM` allowed; `PipelineConfig` rejects non-`SHADOW_SIM` with `ExecutionModeError`; orchestrator refuses live mode; no fallback to another mode.

`tests/pipeline/test_pipeline_adversarial.py` — invalid BUY geometry rejected fail-closed at `StrategySignal` construction, `decision.intent_id != signal.signal_id` rejected at approval construction, stale approval → `STALE_RISK_APPROVAL`, equity mismatch → `RISK_APPROVAL_EQUITY_MISMATCH`, metadata mismatch → `METADATA_MISMATCH`, unsupported symbol → no trade, research origin asserted, operational origin never issued.

`tests/pipeline/test_pipeline_portfolio.py` — `run_portfolio()` submits all signals to single shared `run()`; shared run_id; symbols with insufficient history → rejected.

`tests/pipeline/test_pipeline_portfolio_verification.py` — real positive integration tests for concurrent position limit, deterministic ordering, reversed order invariance, unconfigured symbol rejection, equity-check constraint documentation, drawdown-lock defense-in-depth documentation, shared report across portfolio results. Plus `TestPortfolioConstraintsDocumentation` documenting SIM-05 equity check constraint and drawdown-lock defense-in-depth.

---

## 6. Foundation DB isolation (test-level evidence)

`test_simulation_does_not_create_update_or_reserve_foundation_rows` (in `tests/simulation/test_simulation_foundation_isolation.py`): Foundation DB snapshot identical before and after simulation execution; operational risk gate raises `OperationalRiskGateForbidden`; monkeypatched `evaluate_risk_proposal` never called.

See `INT001_DATABASE_ISOLATION_REPORT.md` for runtime DB-isolation evidence across the full pipeline.

---

## 7. Skipped tests

1 skipped: `test_unsupported_symbol_rejected_independently` (no market data for `UNKNOWN`). No skip conceals a defect. No tests failed.

---

## 8. Conclusion

All 786 application and pipeline tests pass with 1 legitimate skip; 0 failures. The INT-001 pipeline suite (39 tests + 7 portfolio verification = 46 tests) passes in full, including the new positive end-to-end and portfolio risk tests. Evidence supports promotion to review; acceptance pending project lead review.


---

## 9. R4 post-merge verification — PR #4

The figures above describe the earlier R2 test run and are retained as historical evidence. The later R4 implementation was validated by GitHub Actions run #175 on PR #4 head `01b52583c5c739597cae7d95c2e5fdc8cc33d303`:

- Canonical application suite: **793 passed, 1 skipped**.
- Evidence-interface v1.0.1 suite: **134 passed**.
- `python -m compileall -q app tests tools`: PASS.
- `python tools/static_audit.py`: PASS (86 application modules parsed; offline boundary and migration call graph clean).
- Mutation checks: **21/21 targeted mutations detected**.
- Offline-tests job: SUCCESS; release-candidate job: SKIPPED.

The new engine-owned approval regression tests verify that sequential approvals receive the actual engine entry timestamp/equity, a prior realised trade changes the next approval's equity, factory failures are isolated to the affected signal, stale signals do not invoke the factory, invalid factory outputs are rejected, and factory-issued approvals cannot use `OPERATIONAL_FOUNDATION` origin. See `INT001_REMEDIATION_ROUND4_REPORT.md`.

[Run #175](https://github.com/AkshayBorale/Apex_1_trading_bot/actions/runs/46451914806)


---

## 10. R5 exact-head CI verification — PR #6

GitHub Actions run #192 succeeded on PR head `5ae86cf65b7c91fd1ec579d84f29da04c71e364e`:
- Canonical application suite: **795 passed, 1 skipped**.
- Evidence-interface v1.0.1 suite: **134 passed**.
- Application compilation: PASS.
- Application static offline-boundary audit: PASS (86 modules parsed).
- Evidence-interface offline-boundary audit: PASS (0 findings).
- Mutation checks: **21/21** targeted mutations detected.
- Release-candidate job: SKIPPED.

Run: https://github.com/AkshayBorale/Apex_1_trading_bot/actions/runs/46474490074

## 11. R6 exact-head verification — PR #7

GitHub Actions run #193 succeeded on exact PR head `7c3b05ca7ee87e07565e2e4983531c2ec4ca37ed`:
- Canonical application suite: **799 passed, 1 skipped**.
- Evidence-interface v1.0.1 suite: **134 passed**.
- Application compilation: PASS.
- Application static offline-boundary audit: PASS (86 modules parsed).
- Evidence-interface offline-boundary audit: PASS (0 findings).
- Mutation checks: **21/21** targeted mutations detected.
- Release-candidate job: SKIPPED.
- Independent read-only adversarial review: **APPROVE WITH NON-BLOCKING COMMENTS**, no blocking findings.

PR #7 merged at `8bec48f3d27bc4907d5058df915ab99021e34f7f`. Run: https://github.com/AkshayBorale/Apex_1_trading_bot/actions/runs/46478995477

## 12. R7 validation status

R7 adds regressions for:
- An unconfigured symbol returning a per-symbol `DATA_REJECTED` result without aborting an eligible sibling.
- A strategy-evaluation exception returning a per-symbol `STRATEGY_EVALUATED` result without aborting an eligible sibling.

R7 independent Hermes review of pre-correction head `00c3220c81b1f4f6efb79d03961a306e3c1e75f6` found one stale integration test expecting the prior exception behaviour. The test was aligned with the R7 per-symbol `DATA_REJECTED` contract in commit `0ef7e024f0f70bfb3de2e024bec43fe6e43c937f`; it now also asserts that the valid XAUUSD sibling completes with a trade and that requested result order is preserved. Hermes' pre-correction evidence: 19 focused orchestrator tests passed; pipeline suite 60 passed, 1 failed, 1 skipped; full application suite 800 passed, 1 failed, 1 skipped; compileall and static audit passed. These results apply only to the pre-correction SHA and are superseded by corrected exact-head CI run #197 and independent Hermes re-review, both successful. See §13 for the corrected-head evidence. This does not claim final INT-001 acceptance.


---

## 13. R7 corrected exact-head CI and independent re-review — PR #8

PR #8 merged at `330d08a8d030d4e4ea26f0036bf3154df25bd4c2` from exact reviewed head `dbbfc6087724a5866b90fd186335cb850990edfc`.

GitHub Actions run #197 succeeded on that exact PR head:
- Canonical application suite: **801 passed, 1 skipped**.
- Evidence-interface v1.0.1 suite: **134 passed**.
- Application compilation: PASS.
- Application static offline-boundary audit: PASS (86 modules parsed).
- Evidence-interface offline-boundary audit: PASS (0 findings).
- Mutation checks: **21/21** targeted mutations detected.
- Release-candidate job: SKIPPED.

Independent Hermes read-only re-review of the exact corrected head: **APPROVE WITH NON-BLOCKING COMMENTS**. Finding B-1 is resolved. The non-blocking observation R7-OBS-1 notes that the broad strategy-evaluation `except Exception` boundary can also catch programming errors; the implementation retains exception type/message/cause, and no mandatory change was requested.

**Scope limitation:** run #197 verifies the exact PR head. A separate post-merge workflow run on merge commit `330d08a8d030d4e4ea26f0036bf3154df25bd4c2` is not verified. The release-candidate job was skipped. These results do not establish final INT-001 acceptance, release/deployment readiness, profitability, or broker-faithful economics.
