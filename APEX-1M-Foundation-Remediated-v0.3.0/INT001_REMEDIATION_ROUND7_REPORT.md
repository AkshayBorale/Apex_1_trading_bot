# INT-001 Remediation Round 7 — Portfolio Per-Symbol Fault Isolation

**Work order:** INT-001 — End-to-End Product Integration  
**Base commit:** `8bec48f3d27bc4907d5058df915ab99021e34f7f` (R6 merge)  
**Branch:** `fix/int001-r7-portfolio-symbol-isolation`  
**Execution mode:** SHADOW_SIM only  
**Status:** Implementation and regression tests prepared; exact-head CI and independent review pending.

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

## 3. Verification status

R7 exact-head GitHub Actions and independent adversarial review are pending. No R7 pass count, acceptance, release or deployment is claimed.

## 4. Safety boundaries

No MT5/XM connectivity, broker communication, `OrderSend`, `WebRequest`, order submission, live execution, network integration, VPS, systemd, firewall or Chrony changes. No protected Foundation risk/database code is intentionally changed. No strategy profitability or broker-faithful economics are inferred.

G1 remains BLOCKED. Phase 2.3 remains NOT AUTHORIZED. Final INT-001 acceptance remains separate and pending.
