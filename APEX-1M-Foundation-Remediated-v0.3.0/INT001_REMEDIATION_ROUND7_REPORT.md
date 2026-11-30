# INT-001 Remediation Round 7 — Portfolio Per-Symbol Fault Isolation

**Work order:** INT-001 — End-to-End Product Integration  
**Base commit:** `8bec48f3d27bc4907d5058df915ab99021e34f7f` (R6 merge)  
**Branch:** `fix/int001-r7-portfolio-symbol-isolation`  
**Execution mode:** SHADOW_SIM only  
**Status:** Merged through PR #8 at `330d08a8d030d4e4ea26f0036bf3154df25bd4c2` from exact reviewed head `dbbfc6087724a5866b90fd186335cb850990edfc`. Corrected-head CI and independent Hermes re-review passed; a separate post-merge CI run on the merge commit is not verified.

## 1. Findings

### R7-1 — Unconfigured portfolio symbols abort the entire request

The `run_portfolio()` docstring promises one `PipelineResult` per requested symbol, in input mapping order, and says unconfigured symbols produce rejected results. The implementation instead prevalidated every key before result assembly and raised `MarketDataRejectionError` immediately. A single invalid symbol therefore prevented eligible siblings from running and violated the public per-symbol result contract.

**Change:** Move the configured-symbol check into the per-symbol preflight loop. An unconfigured symbol now receives its own `DATA_REJECTED` result and processing continues for other symbols.

### R7-2 — Strategy evaluation exceptions abort the portfolio loop

`StrategyEngine.evaluate_engine_snapshot()` can raise (for example, when a configured pipeline symbol has no corresponding strategy profile). The call was outside per-symbol exception handling, so one symbol's strategy exception escaped `run_portfolio()` and suppressed all later symbols.

**Change:** Convert an exception at the strategy-evaluation boundary into a typed `StrategyRejectionError` result with state `STRATEGY_EVALUATED`, retaining the exception type/message and cause, then continue evaluating sibling symbols. This does not suppress errors from the shared portfolio simulation itself.

## 2. Regression tests

- Unconfigured symbol plus eligible sibling: preserves mapping order, returns `DATA_REJECTED` for the invalid symbol, and still simulates the eligible sibling.
- Strategy exception plus eligible sibling: returns `STRATEGY_EVALUATED` for the failed symbol and still simulates the eligible sibling.

The tests use the real multi-symbol market-data and simulation fixtures; only the strategy failure boundary is injected.

## 3. Independent review and correction

Hermes independently reviewed exact pre-correction head `00c3220c81b1f4f6efb79d03961a306e3c1e75f6` and returned REQUEST CHANGES. Finding B-1 identified an existing integration test, `tests/pipeline/test_pipeline_portfolio_verification.py::TestRunPortfolioReal::test_unconfigured_symbol_fails_closed`, that still expected the old exception-based contract.

Correction in commit `0ef7e024f0f70bfb3de2e024bec43fe6e43c937f` updates the test to assert the R7 contract: the unconfigured symbol returns `DATA_REJECTED`, has no trades, preserves requested result order, and does not prevent the valid XAUUSD sibling from completing with a trade. This supplements the new focused R7 sibling-isolation test.

The Hermes report records 19 focused orchestrator tests passing at the pre-correction head, but the broader suite failed exactly one test: 60 passed, 1 failed, 1 skipped in pipeline tests; 800 passed, 1 failed, 1 skipped in the application suite. Compileall and static audit passed. These results are independent local evidence for the pre-correction SHA only, not evidence for the corrected head.

## 4. Verification status

PR #8 merged at `330d08a8d030d4e4ea26f0036bf3154df25bd4c2`; exact reviewed head: `dbbfc6087724a5866b90fd186335cb850990edfc`.

Corrected-head GitHub Actions run #197 succeeded:
- Application suite: **801 passed, 1 skipped**.
- Evidence-interface v1.0.1 suite: **134 passed**.
- `python -m compileall -q app tests tools`: PASS.
- Application static offline-boundary audit: PASS (86 modules).
- Evidence-interface offline-boundary audit: PASS (0 findings).
- Mutation checks: **21/21** targeted mutations detected.
- Release-candidate job: SKIPPED.

Hermes independently re-reviewed the exact corrected head and returned **APPROVE WITH NON-BLOCKING COMMENTS**. B-1 is resolved. The remaining observation (R7-OBS-1) notes that the broad `except Exception` at strategy evaluation can also catch programming errors; the exception type/message/cause are retained, and Hermes requested no mandatory change.

The CI run is verified for the exact PR head. A separate post-merge workflow run on merge commit `330d08a8d030d4e4ea26f0036bf3154df25bd4c2` is **not verified**. This report does not claim final INT-001 acceptance, release, deployment, profitability, or broker-faithful economics.

## 5. Safety boundaries

No MT5/XM connectivity, broker communication, `OrderSend`, `WebRequest`, order submission, live execution, network integration, VPS, systemd, firewall or Chrony changes. No protected Foundation risk/database code is intentionally changed. No strategy profitability or broker-faithful economics are inferred.

G1 remains BLOCKED. Phase 2.3 remains NOT AUTHORIZED. Final INT-001 acceptance remains separate and pending.
