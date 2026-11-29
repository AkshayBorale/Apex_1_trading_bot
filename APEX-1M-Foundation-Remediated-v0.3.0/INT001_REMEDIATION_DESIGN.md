# INT-001 Remediation Design — P1 Findings

**Branch:** `remediation/int001-p1-portfolio-risk` (from commit `116835e`)  
**Work Order:** INT-001 remediation — P1 positive end-to-end test + P1 portfolio-wide risk state

---

## P1 Finding 1 — Real positive end-to-end orchestrator test

**Problem.** Current pipeline tests never produce a genuine `SELECTED` candidate through the real
`StrategyEngine` via `PipelineOrchestrator.run()`. They either (a) get `NO_TRADE` from insufficient
history (1200 synthetic ticks = 20 minutes < 60 M1 / 30 M5 minimum), or (b) substitute a manually
constructed `StrategySignal` + `run_simulation_direct()`, bypassing the orchestrator's strategy stage.

**Design.** Build a deterministic synthetic `MarketDataEngine` that supplies enough completed
M1/M5 history (65 M1 + 30 M5 candles) plus forward bars after the evaluation instant, using a
zigzag uptrend with pullback (replicating the `trend_context` fixture pattern that existing strategy
tests confirm yields `SELECTED`). Verified by experiment: `StrategyEngine.evaluate_engine_snapshot`
over this engine returns `scan.no_trade=False, selected=1` (TREND_CONTINUATION, BUY, grade B,
score 76.11) through the real engine → snapshot → strategy path.

**Test (`test_pipeline_orchestrator.py`, new class `TestPositiveEndToEnd`):**
1. Build engine with trend data + forward bars + tick at eval time.
2. `PipelineOrchestrator.run("XAUUSD", eval_time)` — no manual `StrategySignal`, no
   `run_simulation_direct()`.
3. Assert `state == SIMULATION_COMPLETED`, `run_mode == "SHADOW_SIM"`.
4. Assert exactly 1 signal generated from the real `ScanResult.selected`.
5. Assert `approval_origin == RESEARCH_SYNTHETIC.value`, `approval_source == SYNTHETIC_RESEARCH_POLICY`.
6. Assert `len(trade_outcomes) >= 1` (at least one terminal trade).
7. Assert identity chain: `snapshot_identity` → `candidate_ids` → `signal_ids` → `approval_ids` → `trade_outcomes[*].signal_id` → `result_digest` matches `summarize()` output digest.
8. Assert `reporting_status == "OK"` and `report` contains `SYNTHETIC / HYPOTHETICAL` label.

**Conftest helper.** `make_trend_market_data_engine(count, scenario="trending")` — registers metadata,
ingests completed M1/M5 candles (zigzag trend ending at eval_time), completes M5, ingests a tick at
eval_time for spread/freshness, returns engine + eval_time.

---

## P1 Finding 2 — Portfolio-wide risk state

**Problem.** `run_multi()` calls `run()` per symbol independently; each `TradeSimulationEngine.run()`
calls `_reset(initial_equity)`, so per-symbol runs have isolated risk state. Portfolio controls
(MAX_CONCURRENT_POSITIONS=1, MAX_DAILY_TRADES=5, daily drawdown lock, loss-streak cooldown) are not
proven across symbols in a single shared risk ledger.

**Design.** Add `PipelineOrchestrator.run_portfolio(symbols, evaluation_time, ...)`:
1. For each symbol: `snapshot_at_replay_time` → `evaluate_engine_snapshot(select_portfolio=True)`
   → 0 or 1 selected candidate per symbol (portfolio pre-selection per symbol).
2. Build `StrategySignal` + `RESEARCH_SYNTHETIC` `RiskApproval` for each selected candidate.
3. Collect forward M1 bars + metadata for each symbol.
4. Submit **all** signals/approvals/bars to a **single** `TradeSimulationEngine.run()` call — the
   engine's supported portfolio input contract (`Sequence[Signal]`, `Mapping[symbol→bars]`,
   `Mapping[symbol→metadata]`, `Mapping[signal_id→approval]`), which maintains one shared equity
   ledger, one `_has_open_position`, one `_trades_by_day`, one `_locked_days`, one `_cooldown_until`,
   one `_consecutive_losses` across all signals in the call (sorted by `evaluation_time, signal_id`).
5. Split the shared `SimulationResult` back into per-symbol `PipelineResult`s by matching
   `signal_id`/`symbol`; each result's `state` reflects that symbol's outcome within the shared run.

**Tests (`test_pipeline_portfolio.py`, new):**
- Two simultaneous eligible signals (two symbols) → exactly one trade opened; second rejected
  `POSITION_ALREADY_OPEN` (MAX_CONCURRENT_POSITIONS=1 proven across symbols).
- Six eligible signals in one UTC day → max 5 trades (MAX_DAILY_TRADES=5 shared across symbols).
- Drawdown lock shared: after a loss pushes day equity below the 2.0% lock, subsequent symbols
  rejected `DAILY_DRAWDOWN_LOCK`.
- Loss-streak cooldown shared: 3 consecutive losses → cooldown; later signals rejected
  `LOSS_STREAK_COOLDOWN`.
- Symbol ordering does not change risk outcomes (reverse symbol order → same accepted/rejected set).

**Constraint.** Protected simulation constants are never weakened; Foundation risk code is untouched.

---

## P2 Finding 1 — Test skip accounting

**Problem.** 4 pipeline tests skip because `forward_quote_bars` returns no bars at
`EVAL_TIME = BASE_TIME + 30min` with only 1200 ticks (20 minutes) of data. The CHANGELOG/test
report falsely claimed "4 pre-existing skips"; these skips were introduced by INT-001 test data.

**Fix.** Increase adversarial-test engine data to cover forward bars after EVAL_TIME so the 4 tests
run (`test_stale_approval_rejected`, `test_approval_equity_mismatch_rejected`,
`test_metadata_mismatch_rejected`, `test_unsupported_symbol_rejected_independently`). Do not remove
skips artificially — fix the data so they execute. Update all reports/CHANGELOG with accurate counts
(30 passed, 0 skipped for pipeline suite after fix; full suite accordingly).

---

## P2 Finding 2 — Reporting contract

**Problem.** `orchestrator._completed_result` calls `summarize(sim_result, label="SYNTHETIC /
HYPOTHETICAL")` but discards the result (`reporting_status = "OK"` hardcoded, report never stored).

**Fix.** Add `report: Optional[dict] = None` to `PipelineResult`. Capture `summarize()` output into
`PipelineResult.report`; set `reporting_status` from the result. Test that report content is
returned, carries `SYNTHETIC / HYPOTHETICAL` label, and is traceable (contains `result_digest`
matching `PipelineResult.result_digest`, trade rows matching `trade_outcomes`).

---

## Additional checks

- **approval.py:** remove the useless `approval_identity_problem(signal, None)` call (result
  discarded; identity is checked inline via `decision.intent_id != signal.signal_id`).
- **config.py / orchestrator:** `run()` validates `symbol in config.symbols` (fail closed for
  requested-but-unconfigured symbols).
- **Digest semantics:** document `run_id` and `result_digest` input identity/provenance in
  `models.py` docstrings.
- **Costs disclosure:** costs are applied exactly once inside `TradeSimulationEngine.run()`;
  commission/swap/slippage remain `UNAVAILABLE` (fully-adjusted unavailable) — disclosed in
  report, not worked around.

---

## Verification

- Full suite: `python -m pytest -q tests`
- `python -m compileall -q app tests tools`
- `python tools/static_audit.py`
- Commit and push `remediation/int001-p1-portfolio-risk` (no amend/force-push of `116835e`).
