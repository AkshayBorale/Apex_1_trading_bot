# INT-001 Remediation Round 2 — Portfolio-Level Verification

**Branch:** `remediation/int001-p2-portfolio-verification` (from commit `e4afeb9`)  
**Work Order:** INT-001 Round 2 — Portfolio-Level Verification  
**Execution mode:** SHADOW_SIM only

---

## Summary

This remediation implements the portfolio-level risk verification required by the independent review (P1 findings 1-2, P2 findings 1-2, plus additional checks). All changes are on branch `remediation/int001-p2-portfolio-verification` based on commit `e4afeb9` (which itself is on `feature/int001-shadow-pipeline`).

---

## Changes

### Source Code

**`app/pipeline/orchestrator.py`**
- `run_portfolio(symbol_times: Mapping[str, datetime])` — new signature accepting per-symbol evaluation times; submits all selected signals to a **single** `TradeSimulationEngine.run()` call with shared risk ledger (one position, one daily trade cap, one drawdown lock, one loss-streak cooldown).
- Portfolio results share a single `run_id` and the shared `SimulationResult`'s structured report (SYNTHETIC / HYPOTHETICAL label) across all symbols.
- Reports are attached to **all** portfolio results (executed and rejected) from the shared simulation.
- Unconfigured symbols fail closed with `MarketDataRejectionError` at `run_portfolio` entry.
- Duplicate symbols impossible (mapping keys are unique).

**`app/pipeline/approval.py`**
- Removed unused `approval_identity_problem(signal, None)` call; identity validated inline via `decision.intent_id == signal.signal_id`.

**`app/pipeline/models.py`**
- Added `report: Optional[dict]` field to `PipelineResult` for structured simulation report.
- Documented `run_id` and `result_digest` input identity/provenance semantics.

### Tests

**`tests/pipeline/conftest.py`**
- Added `make_multi_symbol_trend_engine()` — builds a shared `MarketDataEngine` with trend data for multiple symbols at their own evaluation instants, then runs the real `StrategyEngine` per symbol to obtain genuine `SELECTED` candidates and their entry/stop/target levels, then generates resolution-targeted forward bars (win/loss/open).
- Added `make_strategy_engine_with_symbols()` — creates a `StrategyEngine` with profiles for arbitrary symbols (copies XAUUSD profile).
- Added `make_multi_symbol_pipeline_config()` — creates `PipelineConfig` for multiple symbols.
- Added `quick_win` / `quick_loss` resolution types for quick-resolving trades.

**`tests/pipeline/test_pipeline_portfolio_verification.py` (new)**
Real integration tests through `PipelineOrchestrator.run_portfolio()`:
- `test_two_simultaneous_signals_open_only_one_position` — MAX_CONCURRENT_POSITIONS=1 proven across symbols.
- `test_deterministic_ordering_identical_timestamps` — same timestamp → lower `signal_id` wins.
- `test_reversed_input_order_same_risk_decisions` — input order doesn't change risk outcomes.
- `test_unconfigured_symbol_fails_closed` — unknown symbols raise `MarketDataRejectionError`.
- `test_equity_check_prevents_sequential_trades` — documents SIM-05: after first trade changes equity, subsequent signals rejected with `RISK_APPROVAL_EQUITY_MISMATCH`.
- `test_drawdown_lock_defense_in_depth` — documents constraint: 3-loss cooldown (1.5% drawdown) triggers before daily drawdown lock (2.0%).
- `test_report_reflects_shared_simulation` — all portfolio results share run_id and report.

**`tests/pipeline/test_pipeline_portfolio.py`**
- Updated to new `run_portfolio(symbol_times)` signature.

**`tests/pipeline/test_pipeline_adversarial.py`**
- Increased engine data to 3600 ticks so 3 previously-skipped tests now execute (1 legitimate skip retained).

### Documentation

- `INT001_REMEDIATION_DESIGN.md` — remediation design document.
- Updated `INT001_TEST_REPORT.md` with accurate skip accounting (786 passed, 1 skipped; pipeline 39 passed, 1 skipped).
- Updated `CHANGELOG.md` with remediation details.
- Updated `INT001_IMPLEMENTATION_REPORT.md` with correct commit SHA and branch state.

---

## Verification Results

| Check | Result |
|---|---|
| Full application + pipeline suite (`python -m pytest -q tests`) | **786 passed, 1 skipped** |
| Pipeline suite (`tests/pipeline`) | 39 passed, 1 skipped |
| Compilation (`compileall -q app tests tools`) | OK |
| Static audit (`tools/static_audit.py`) | **PASS** (86 modules) |

### Skip Accounting (Corrected)

The earlier report incorrectly described 4 skips as "pre-existing." Those skips were introduced by INT-001's `test_pipeline_adversarial.py` due to insufficient engine data (1200 ticks = 20 min < 30 min forward bars). Remediation increased engine data to 3600 ticks, so 3 of 4 formerly-skipped tests now execute. The remaining skip is legitimate and retained:

| Test | Skip Reason |
|---|---|
| `test_pipeline_adversarial.py::test_unsupported_symbol_rejected_independently` | No market data exists for `UNKNOWN` symbol; `forward_quote_bars` returns no bars. |

---

## Known Constraints (Documented, Not Worked Around)

1. **SIM-05 Equity Check**: The simulation engine requires approval equity to match the simulation equity at both issuance and entry time (exact match). Sequential trades in a portfolio run fail this check after the first trade changes equity (`RISK_APPROVAL_EQUITY_MISMATCH`). This prevents the daily trade cap test from executing 6 sequential trades in one portfolio run. Documented in `test_equity_check_prevents_sequential_trades`.

2. **Drawdown Lock vs. Loss-Streak Cooldown**: With `risk_fixed_percent=0.5` and `LOSS_STREAK_BREAKER=3`, three consecutive losses produce ~1.5% drawdown. The 3-loss cooldown triggers before the 2.0% daily drawdown lock can be reached. `DAILY_DRAWDOWN_LOCK` remains a defense-in-depth code path in the engine. Documented in `test_drawdown_lock_defense_in_depth`.

3. **Deduplicator State**: The `StrategyEngine`'s `Deduplicator` is stateful across evaluations. Evaluating multiple symbols with similar patterns in the same engine instance causes `DUPLICATE_SIGNAL` rejections. Tests use real `StrategyEngine()` per test (fresh instance) and avoid evaluating similar patterns in the same engine.

---

## Git State

- Branch: `remediation/int001-p2-portfolio-verification` (from `e4afeb9`)
- Commit: `e4afeb9` preserved; no amend/force-push.
- Files committed: 12 files (source, tests, docs).
- PR #1 and PR #3 untouched.

---

## Acceptance

Acceptance remains pending independent project lead review. No merge, no PR creation, no VPS/broker changes, G1 BLOCKED, Phase 2.3 NOT AUTHORIZED, SHADOW_SIM ONLY maintained.