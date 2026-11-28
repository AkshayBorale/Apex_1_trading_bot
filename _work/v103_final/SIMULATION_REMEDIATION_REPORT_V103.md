# APEX-1M Trade Simulation Engine v1.0.3 — Remediation and Audit Report

**Status: OFFLINE / SHADOW_SIM ONLY.** No broker, MT5, XM, network, VPS, SSH,
systemd, Wine or order path was used or added. No live or Demo execution was
performed. G1 remains **BLOCKED**; Phase 2.3 remains **NOT AUTHORIZED**.

Baseline: `APEX-1M-Trade-Simulation-Engine-v1.0.2`. The baseline archive was
preserved unchanged; all v1.0.3 work is in a separate working copy.

## 1. What was inspected

* The authoritative v1.0.2 source, tests, manifests, reports and protected-file
  manifest.
* Claude's partial v1.0.3 change. The only source delta was a three-line patch
  in `app/simulation/engine.py::_resolve`; it returned `entry_bar` as the
  "last valid" bar, returned the post-gap timestamp as `exit_time`, and left
  two assigned locals unused. It did not build structured gap metadata and did
  not remove the `exit_bar or entry_bar` fallback in `_execute`.
* The full simulation call graph: `engine.py`, `models.py`, `costs.py`,
  `risk.py`, `reporting.py`, `enums.py`, plus the public market-data and
  strategy models consumed by the simulator.
* The protected 13 Foundation files and their SHA-256 hashes.

## 2. SIM-06 implementation

### 2.1 Last valid observation

`_resolve` tracks `last_valid_bar`, initialised to the entry bar and advanced
only after a chronologically accepted forward bar has been processed. On a gap
it returns that bar, never the first post-gap bar and never the entry bar when
later valid bars exist. `_execute` now uses an explicit `observation_bar` and
has no `exit_bar or entry_bar` fallback.

For a `DATA_GAP` trade:

* `exit_time` and `exit_price` are `None`;
* `last_price` is the last valid pre-gap executable close;
* `unrealised_pnl` / `unrealised_r` are reported (explicitly unrealised);
* realised `gross_pnl`, spread cost and spread-adjusted P&L are zero;
* realised equity is unchanged;
* the trade is appended to `unresolved_trades` and excluded from resolved
  win/loss, expectancy, profit factor, drawdown and streak metrics;
* `_has_open_position` remains `True`, so the one-position slot is retained and
  a later logical entry is rejected with `POSITION_ALREADY_OPEN`.

### 2.2 Structured gap evidence

`app/simulation/models.py::DataGap` carries:

| Field | Meaning |
|---|---|
| `classification` | `INTERNAL_DATA_GAP`, `KNOWN_MARKET_CLOSURE`, `INCOMPLETE_FUTURE_COVERAGE`, `UNKNOWN_INTERVAL` |
| `last_valid_bar` | full `QuoteBar` (OHLC, source, provenance) |
| `last_valid_candle_timestamp` | start of the last valid pre-gap candle |
| `expected_next_timestamp` | `last_valid_bar.end_time` |
| `first_post_gap_timestamp` | start of the first post-gap candle, evidence only |
| `first_post_gap_bar` | full post-gap `QuoteBar`, evidence only |
| `missing_interval_start` / `_end` | expected next / first post-gap |
| `missing_candle_count` | whole missing M1 intervals |
| `gap_duration` | positive `timedelta` in whole M1 intervals |
| `detected_at` | UTC timestamp when the gap was observed |
| `data_source` / `source_provenance` | last valid candle provenance |
| `calendar_source` | trusted calendar authority, when applicable |
| `reason` | deterministic explanatory text |

All timestamps are timezone-aware UTC. `DataGap.to_dict()` provides a stable
machine representation used by the report and the result digest.

### 2.3 Gap classification

`app/simulation/market_calendar.py` defines a minimal `MarketCalendar`
protocol (`source`, `covers(start, end)`, `is_closed(start, end)`). The engine
never invents a calendar.

* No calendar: `INTERNAL_DATA_GAP`. The reason explicitly says the interval is
  not assumed to be a closure.
* Trusted calendar covers the interval and reports closed:
  `KNOWN_MARKET_CLOSURE`. The position still remains unresolved; no recovery
  policy is authorized.
* Trusted calendar covers the interval and reports open: `INTERNAL_DATA_GAP`.
* Trusted calendar does not cover the interval, or raises, or returns a
  non-boolean: `UNKNOWN_INTERVAL`. Closure is never assumed.
* Dataset ends before the outcome horizon: `TradeResult.OPEN` with
  `INCOMPLETE_FUTURE_COVERAGE`; no post-gap candle exists.

`TradeSimulationEngine.detect_gaps(bars, calendar=None)` returns every internal
gap in a chronologically ordered feed as evidence. It never resolves a trade.

### 2.4 Completed trades stay completed

A trade resolved before a later gap is `TARGET`, `STOP`, `TARGET_GAP`,
`STOP_GAP` or `EXPIRY` with a real exit and realised P&L. A later gap is not
attached to that trade and cannot retroactively invalidate it.

## 3. SIM-07 implementation

* `ApprovalOrigin` remains exactly `OPERATIONAL_FOUNDATION` and
  `RESEARCH_SYNTHETIC`. It is a classification label, **not** cryptographic
  proof of who created the approval; the trust architecture was not expanded.
* `RiskApproval.origin` has no operational default. Construction without an
  origin raises `MissingApprovalOrigin`; null, empty, stringly-typed and other
  invalid values raise `ValueError`.
* `approval_from_decision(..., origin=...)` now requires `origin` as a
  keyword-only argument. Omitting it is a `TypeError`; passing `None` raises
  `MissingApprovalOrigin`. There is no `OPERATIONAL_FOUNDATION` default.
* `TradeSimulationEngine._process_signal` rejects any approval whose `origin`
  is not an `ApprovalOrigin` instance with `RISK_APPROVAL_MISMATCH`, before
  identity or equity checks. A forged string/`None` cannot reach
  `_execute`.
* `RiskApproval.to_dict()` / `from_dict()` are explicit. A missing, null,
  empty or invalid serialized origin is rejected; a valid origin round-trips
  unchanged. The origin is preserved in the trade, events (via the approval
  mapping and trade record), report `approval_origins`, report trade rows and
  the result digest. The digest binding of approval provenance was added in
  the final remediation (SIM-07-F4); the earlier v1.0.3 build omitted those
  fields while this report claimed they were included.

## 4. Findings and fixes

| ID | Severity | File / function | Finding | Fix | Regression test | Status |
|---|---|---|---|---|---|---|
| SIM-06-F1 | HIGH | `engine.py::_resolve`, `_execute` | Post-gap candle used as the exit/last-valid mark; post-gap timestamp presented as `exit_time`; existing test asserted `exit_price is not None` | Track `last_valid_bar`; `exit_time=None`, `exit_price=None`; remove `exit_bar or entry_bar` fallback; enforce unresolved trade contract | `test_sim06_first_post_gap_candle_is_not_the_exit_or_last_valid_mark`, `test_sim06_post_gap_price_never_leaks_into_a_realised_exit_field` | FIXED |
| SIM-06-F2 | HIGH | `engine.py::_resolve` (partial v1.0.3) | Returned `entry_bar` as last valid even when later valid bars existed | Return the tracked `last_valid_bar` | `test_sim06_multiple_valid_candles_preserve_the_latest_one` | FIXED |
| SIM-06-F3 | HIGH | `models.py`, `engine.py`, `enums.py` | No structured gap metadata or classification; closure could not be distinguished from missing data | `DataGap`, `GapClassification`, `MarketCalendar`, `detect_gaps` | `test_sim06_multiple_gaps_are_detected_and_represented`, `test_sim06_known_market_closure_uses_trusted_calendar_metadata`, `test_sim06_unknown_closure_is_never_silently_assumed`, `test_sim06_incomplete_future_coverage_is_distinct_from_internal_gap` | FIXED |
| SIM-06-F4 | MEDIUM | `engine.py::_execute`, `_resolve` | `OPEN` trades reported `last_price`/`unrealised` at the entry bar, not the final feed bar | `_resolve` returns the final feed bar for `OPEN`; `_execute` uses it | `test_sim06_open_trade_reports_the_final_feed_bar_not_the_entry_bar` | FIXED |
| SIM-06-F5 | MEDIUM | `engine.py::_execute` | `last_price`/`unrealised` were only set for `OPEN`, not `DATA_GAP` | Set for both unresolved outcomes; `SimulatedTrade` requires them | `test_sim06_unresolved_trade_creates_no_realised_pnl_or_equity_change`, `test_sim06_last_valid_pre_gap_candle_is_preserved` | FIXED |
| SIM-06-F6 | LOW/MEDIUM | `reporting.py::render_markdown` | Only `OPEN` was treated as unresolved; `DATA_GAP` was rendered with zero R like a resolved trade | Use `item["resolved"]`; unresolved section exposes classification and evidence | `test_sim06_unresolved_trade_remains_in_reports_with_gap_evidence` | FIXED |
| SIM-06-F7 | MEDIUM | `models.py::SimulationResult.digest` | Digest omitted gap evidence, last price and unrealised P&L | Include `gap`, `last_price`, `unrealised_pnl` | `test_sim06_report_serialization_and_digest_are_deterministic`, `test_sim06_replay_produces_the_same_trades_events_and_gap_evidence` | FIXED |
| SIM-06-F8 | HIGH | `tests/simulation/test_sim06_sim07_regressions.py` | Test locked in the post-gap contamination by requiring an `exit_price` | Corrected to require `exit_time is None`, `exit_price is None`, last valid close and classification | updated test | FIXED |
| SIM-07-F1 | HIGH | `risk.py::approval_from_decision` | `origin` defaulted to `OPERATIONAL_FOUNDATION` | Required keyword-only `origin`; `None` raises `MissingApprovalOrigin` | `test_sim07_wrapper_requires_an_explicit_origin_and_never_defaults_operational` | FIXED |
| SIM-07-F2 | MEDIUM | `engine.py::_process_signal` | Origin check only tested `is None`; a forged string would pass and later crash on `.value` | `isinstance(origin, ApprovalOrigin)`; reject with `RISK_APPROVAL_MISMATCH` | `test_sim07_forged_origin_is_rejected_by_the_engine` | FIXED |
| SIM-07-F3 | MEDIUM | `models.py::RiskApproval` | No explicit serialization/deserialization contract for origin | `to_dict` / `from_dict` with missing/null/empty/invalid rejection and round-trip preservation | `test_sim07_serialization_round_trip_preserves_origin_and_rejects_bad_payloads` | FIXED |
| SIM-07-F4 | HIGH | `models.py` / `SimulationResult.digest` | Digest omitted `approval_source`, `approval_intent_id` and `approval_origin`, so runs differing only in approval authority produced identical digests despite the report claiming origin was included | Include all three approval provenance fields in each trade's canonical digest payload | `test_different_origins_with_identical_trades_produce_different_digests`, `test_changing_approval_source_changes_the_digest`, `test_changing_approval_intent_identity_changes_the_digest`, `test_digest_payload_binds_approval_intent_id_directly`, `test_same_input_and_origin_reproduce_the_same_digest`, `test_summarize_reports_the_updated_digest` | FIXED |
| SIM-04-F1 | MEDIUM | `costs.py::conservative_exit_spread`, `engine.py::_execute` | Exit spread was floored at the entry spread, replacing a narrower observed exit spread | `observed_exit_spread`; alias retained; engine charges the observed exit spread | updated `test_simulation_variable_spread.py`, `test_sim04_observed_exit_spread_is_not_replaced_by_the_entry_spread` | FIXED |
| SIM-06-F9 | LOW | `engine.py` | No public helper to represent multiple gaps | `detect_gaps` evidence API | `test_sim06_multiple_gaps_are_detected_and_represented` | FIXED |

No HIGH or CRITICAL finding remains open after these fixes.

## 5. SIM-01 through SIM-05 re-audit

| Finding | Source inspection | Existing/added test | Result |
|---|---|---|---|
| SIM-01 identity | `approval_identity_problem` requires signal id, approval signal id and decision intent id to agree; `_seen_signals` and `_consumed_intents` block replay | `test_matching_signal_approval_and_intent_produce_one_entry`, `test_correct_outer_id_with_wrong_decision_intent_is_rejected`, `test_a_decision_reused_for_a_second_signal_is_rejected`, `test_sim01_replayed_signal_cannot_create_a_second_trade` | PASS |
| SIM-02 offline isolation | `risk.py` disables `FoundationRiskGate`; simulation does not import `app.db` or `evaluate_risk_proposal`; no reservation/audit writes | `test_simulation_foundation_isolation.py` (DB snapshot unchanged; risk engine monkeypatched to fail; module text has no DB/risk-engine dependency), offline audit | PASS |
| SIM-03 cross-midnight | `_equity_before(_utc_day_start(entry))`; realised exits are appended with their UTC exit time; sticky `_locked_days` | `test_simulation_daily_baseline.py` (loss after midnight locks the new day; profit does not; lock sticky; midnight entry/exit deterministic) | PASS |
| SIM-04 variable spread | Entry spread from the entry bar, exit spread from the exit bar; `compute_costs` charges `(entry + exit)/2` exactly once; no entry-spread substitution | `test_simulation_variable_spread.py`, `test_simulation_costs.py`, `test_sim04_observed_exit_spread_is_not_replaced_by_the_entry_spread` | PASS |
| SIM-05 approval equity | `_equity_at(approved_at)` and `_equity_at(entry_time)` must both equal `approval.equity`; stale/mismatched equity is rejected | `test_simulation_risk_identity.py`, `test_sim05_stale_approval_equity_is_rejected_after_a_resolved_trade` | PASS |

## 6. Capital-protection invariant audit

| Invariant | Implementation evidence | Test evidence | Result |
|---|---|---|---|
| Risk per trade ≤ 0.5% | `SimulationConfig.risk_fixed_percent` mirrors protected `RISK_FIXED_PERCENT`; `budget = entry_equity * 0.005`; `risk_amount > budget` rejects | `test_stop_based_risk_above_half_percent_is_rejected`, `test_sim06_minimum_risk_boundary_and_no_recovery_sizing` | PASS |
| Daily drawdown 2.0% lock | `drawdown_fraction = 0.02`; day-open versus current equity | `test_two_one_percent_gap_losses_trigger_the_daily_drawdown_lock` | PASS |
| Account-wide and APEX-isolated scope | The simulator is APEX-only (one position, APEX signals) and uses its own equity ledger; the protected operational engine remains unchanged and separately tested | `test_simulation_foundation_isolation.py`, protected Foundation suite | PASS (simulation scope) |
| Day-start versus current equity | `_equity_before(_utc_day_start(entry_bar.start_time))` | `test_simulation_daily_baseline.py` | PASS |
| Realised plus floating net P&L | The simulator checks drawdown only when no position is open (one-position rule), so floating P&L at the check is zero; unrealised P&L is reported for unresolved positions but never realised. The operational engine's floating P&L path is protected and unchanged | `test_simulation_portfolio.py`, `test_sim06_unresolved_trade_creates_no_realised_pnl_or_equity_change` | PASS |
| Commission/swap exactly once | `compute_costs` charges commission per lot round trip and swap per lot per holding day once; spread is `(entry+exit)/2` once | `test_simulation_costs.py` | PASS |
| Sticky daily lock | `_locked_days` set; every later entry that day rejects | `test_a_loss_that_starts_the_day_locked_stays_locked_all_day` | PASS |
| Max one APEX position | `_has_open_position`; unresolved positions retain it | `test_one_active_position_blocks_overlapping_signals`, `test_sim06_unresolved_trade_continues_to_occupy_the_one_position_slot` | PASS |
| Max five executed logical trades | `_trades_by_day` incremented before execution; sixth rejects | `test_five_entries_per_utc_day_and_sixth_is_rejected` | PASS |
| Three losses → 30-minute cooldown | `_consecutive_losses`, `_cooldown_until`; only resolved net losses count | `test_three_losses_trigger_the_thirty_minute_cooldown` | PASS |
| Spread / stop ≤ 20% | `spread / stop_distance > spread_guard` rejects | `test_spread_to_stop_guard_uses_twenty_percent_limit`, `test_bid_ask_spread_guard_uses_the_entry_quote` | PASS |
| Minimum reward/risk 1:2 | `min_reward_risk = 2.00`; both signal geometry and executable geometry checked | `test_reward_risk_below_one_to_two_is_rejected` | PASS |
| Minimum-lot risk ≤ budget | `min_risk > budget` rejects | `test_minimum_lot_overflow_is_rejected` | PASS |
| No martingale/grid/averaging/recovery sizing | No sizing/recovery code exists; the approved volume is used verbatim | `test_sim06_minimum_risk_boundary_and_no_recovery_sizing`; source audit | PASS |
| Mandatory SL/TP | Every signal must carry stop/target; resolved trades use them | lifecycle/pricing tests | PASS |
| ML authority | No ML import or model path; static audit forbids numpy/sklearn/lightgbm | `tools/static_audit.py` | PASS |
| Unresolved not counted as win/loss | `TradeResult.DATA_GAP`/`OPEN` are unresolved; metrics filter `resolved` | `test_sim06_unresolved_trades_are_excluded_from_resolved_metrics` | PASS |
| Data gap cannot bypass position/risk locks | unresolved `_has_open_position = True`; duplicate/replay guards remain | `test_sim06_unresolved_trade_continues_to_occupy_the_one_position_slot`, `test_sim01_replayed_signal_cannot_create_a_second_trade` | PASS |
| No protection constant weakened | `app/config.py` hash unchanged; `SimulationConfig` rejects altered protected limits | `test_protected_files_are_byte_identical`, `test_protected_limits_are_unchanged_and_cannot_be_weakened` | PASS |

## 7. Broader simulation-engine audit

| Area | Finding | Status |
|---|---|---|
| Timestamp timezone awareness | `QuoteBar`, `DataGap`, `RiskApproval`, events and trades require UTC; naive timestamps raise | PASS |
| M1 ordering/duplicates | `_validate_feed` rejects duplicate, overlapping and unsorted bars; `detect_gaps` does the same | PASS |
| Candle completeness/OHLC validity | `QuoteBar` requires exactly 60 seconds; `Ohlc` validates high/low | PASS |
| Missing intervals/future coverage | Structured `DataGap` with internal/closure/unknown/incomplete classifications | FIXED |
| Future data leakage | Entries use the entry bar open; resolution starts at `bars[index+1:]`; no same-bar exit | PASS |
| Source provenance | `QuoteBar` provenance is validated and carried into `DataGap` | PASS |
| Deterministic replay | No clock; sorted signals/events; deterministic IDs and digest including gap evidence and approval provenance | PASS |
| Entry eligibility | First completed M1 at/after evaluation; stale/expired/no-forward rejected | PASS |
| SL/TP resolution | Intrabar stop-first policy preserved; gap-through-open resolves at the executable open | PASS |
| Unresolved lifecycle | Position retained; no fabricated exit/P&L/equity; later entries blocked | FIXED |
| Trade dedup/event ordering | `_seen_signals`, `_consumed_intents`; events sorted by `(timestamp, sequence)` | PASS |
| Spread/commission/swap/slippage | Independent entry/exit spread; costs charged once; unavailable costs stay `None` | PASS (SIM-04 residual fixed) |
| Volume/contract/decimal arithmetic | Decimal throughout; contract size or tick economics; no float sizing | PASS |
| Equity reconciliation | Only resolved `account_delta` changes `_equity`; unresolved equity unchanged | PASS |
| Reports | Resolved/unresolved counts, resolved-only metrics, deterministic ordering, gap evidence, origin, stable digest binding approval provenance | FIXED |
| Offline boundary | No network/broker/MT5/order/DB/clock code; audit passes | PASS |

## 8. Verification evidence

All commands were run from the v1.0.3 working copy on Python 3.9.6 with
pytest 8.4.2.

| Command | Exit | Result |
|---|---:|---|
| `python3 -m pytest tests/simulation -q` | 0 | **139 passed** |
| `python3 -m pytest -q` | 0 | **773 passed** |
| `python3 -m compileall -q app tests tools` | 0 | compiles |
| `python3 tools/trade_simulation_audit.py` | 0 | PASS (8 simulation modules) |
| `python3 tools/static_audit.py` | 0 | PASS (81 app modules) |
| `python3 tools/strategy_documentation_audit.py` | 0 | PASS (7 documents, 3 paths) |
| `python3 tools/documentation_arithmetic_audit.py` | 0 | PASS (3 Decimal fixtures) |
| `python3 tools/trade_simulation_report.py` | 0 | PASS; deterministic synthetic report regenerated |

The following foundation-level audits require the full Foundation tree or the
market-data documentation set, which is not part of the standalone simulation
package. They were attempted and failed with `FileNotFoundError`, not a
product-code failure:

| Command | Exit | Exact environment limitation |
|---|---:|---|
| `python3 tools/documentation_audit.py` | 1 | `FileNotFoundError: .../_work/v103/deliverables/stage-a/src/part1.md` |
| `python3 tools/revision43_documentation_audit.py` | 1 | same missing Foundation review package |
| `python3 tools/market_data_documentation_audit.py` | 1 | `FileNotFoundError: .../_work/v103/MARKET_DATA_ARCHITECTURE.md` |

The standalone package's applicable audits (simulation offline, static,
strategy documentation, arithmetic) all pass.

## 9. Protected files

All 13 protected Foundation files are byte-identical to the authoritative
v1.0.2 baseline. The hashes are recorded in
`SIMULATION_PROTECTED_HASH_COMPARISON.md` and asserted by
`tests/simulation/test_simulation_offline.py`.

## 10. Remaining limitations and deferred work

1. **No closure-aware recovery.** A trusted `KNOWN_MARKET_CLOSURE` is
   classified and the position remains unresolved. Resuming resolution after a
   closure would be a new resolution policy; it is not authorized and was not
   introduced.
2. **No default trading calendar.** Without injected trusted metadata, a gap is
   conservatively `INTERNAL_DATA_GAP` or `UNKNOWN_INTERVAL`; a closure is never
   assumed.
3. **No tick-level exit spread.** The exit bar's first observed spread remains
   the documented proxy.
4. **OHLC ambiguity.** Stop and target in one bar remains a stop; a gap through
   the open can produce worse-than-1R losses.
5. **MID-only approximation.** MID-only feeds require an explicit spread and
   are flagged approximate.
6. **Costs.** Commission, swap and realised slippage remain `UNAVAILABLE`
   unless explicitly supplied; the fully adjusted tier is absent without all
   three.
7. **No persistence.** Restart is a fresh engine over identical inputs.
8. **Origin is a label.** `OPERATIONAL_FOUNDATION` / `RESEARCH_SYNTHETIC` are
   explicit classifications, not cryptographic proof of authorship.
9. **No profitability/production claim.** Synthetic results are hypothetical;
   this is not evidence of profitability, predictive accuracy, production
   readiness, Demo readiness or live readiness.

## 11. Status

SIM-06 and SIM-07 are implemented in product code and verified by the public
simulation flow. SIM-01 through SIM-05 were re-audited against source and tests.
The capital-protection invariants and the offline boundary were re-verified. No
HIGH or CRITICAL finding remains open. G1 remains BLOCKED; Phase 2.3 remains NOT
AUTHORIZED; execution remains SHADOW_SIM only.
