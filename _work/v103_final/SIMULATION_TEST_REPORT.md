# Trade Simulation Engine v1.0.3 — Test Report

Date: 2026-11-27 · Python 3.9.6 · pytest 8.4.2 · offline

## 1. Commands and results

Run from the v1.0.3 package root and repeated from a clean ZIP extraction
(section 7).

| Command | Exit | Result |
|---|---:|---|
| `python3 -m pytest tests/simulation -q -ra` | 0 | **139 passed**, 0 failed, 0 skipped |
| `python3 -m pytest -q -ra` | 0 | **773 passed**, 0 failed, 0 skipped |
| `python3 -m compileall -q app tests tools` | 0 | compiles |
| `python3 tools/trade_simulation_audit.py` | 0 | PASS (8 simulation modules) |
| `python3 tools/static_audit.py` | 0 | PASS (81 app modules) |
| `python3 tools/strategy_documentation_audit.py` | 0 | PASS (7 documents, 3 paths) |
| `python3 tools/documentation_arithmetic_audit.py` | 0 | PASS (3 Decimal fixtures) |
| `python3 tools/trade_simulation_report.py` | 0 | PASS; deterministic report regenerated |

Baseline v1.0.2: **99 simulation / 733 total**. v1.0.3 adds **34** dedicated
SIM-06/SIM-07 matrix tests and the final SIM-07-F4 remediation adds **6**
digest-provenance tests (99 + 34 + 6 = 139; 733 + 40 = 773). No test was
skipped, deleted or weakened. The one existing SIM-06 assertion that required
a fabricated `exit_price` was corrected to assert the unresolved contract.

### Environment-limited foundation audits

These audits require the full Foundation review tree or market-data
documentation, which is not part of the standalone simulation package. They
were attempted and failed with `FileNotFoundError`; this is a packaging
limitation, not a product-code failure.

| Command | Exit | Exact error |
|---|---:|---|
| `python3 tools/documentation_audit.py` | 1 | missing `deliverables/stage-a/src/part1.md` |
| `python3 tools/revision43_documentation_audit.py` | 1 | missing `deliverables/stage-a/src/part1.md` |
| `python3 tools/market_data_documentation_audit.py` | 1 | missing `MARKET_DATA_ARCHITECTURE.md` |

## 2. Simulation test files

| File | Count | Covers |
|---|---:|---|
| `test_simulation_pricing.py` | 7 | Long ask/bid, short bid/ask, MID-only approximation, invalid/partial quotes, naive timestamps, one entry/exit event |
| `test_simulation_lifecycle.py` | 9 | Long/short target and stop, same-candle conservative stop, gap loss, expiry, unresolved, no forward data, stale signal, duplicate signal, bad feed |
| `test_simulation_risk.py` | 13 | Missing/rejected/stale/future/mismatched approvals, 0.5% risk cap, min-lot overflow, volume grid/bounds, spread guard, RR, metadata/version, protected config |
| `test_simulation_risk_identity.py` | 15 | SIM-01 identity, consumed intents, SIM-05 approval equity at issue and entry |
| `test_simulation_portfolio.py` | 4 | One position, five entries/day, 2% daily lock, 3-loss cooldown |
| `test_simulation_costs.py` | 5 | Full round-trip spread, commission/swap/slippage availability, fully adjusted tier, 2x/3x stress, MID explicit spread |
| `test_simulation_daily_baseline.py` | 6 | SIM-03 day-start equity, cross-midnight loss, sticky lock, deterministic midnight entry/exit |
| `test_simulation_determinism.py` | 4 | Repeat/reversed-order replay, restart, stable unique IDs, duplicate signal |
| `test_simulation_reporting.py` | 4 | Required report sections, per-trade R multiples, deterministic JSON, synthetic/limitation disclosures |
| `test_simulation_offline.py` | 5 | Offline audit pass, forbidden import/clock/token detection, CLI exit codes, protected hashes, protected limits |
| `test_simulation_foundation_isolation.py` | 5 | SIM-02 DB snapshot unchanged, risk engine never called, no DB/risk-engine dependency, origin distinction |
| `test_simulation_integration.py` | 3 | Strategy Engine signal/provenance intake, Foundation risk approval, fail-closed gate without context |
| `test_simulation_variable_spread.py` | 10 | SIM-04 entry/exit spread independence, observed exit spread, guard and cost arithmetic |
| `test_sim06_sim07_regressions.py` | 9 | v1.0.2 SIM-06/SIM-07 regression tests, corrected for v1.0.3 |
| `test_sim06_sim07_v103_matrix.py` | 34 | Full 24-scenario matrix plus additional audit findings |
| `test_sim07_digest_provenance.py` | 6 | SIM-07-F4 digest provenance: origin/source/intent binding, determinism, summarize |
| **Total** | **139** | |

## 3. Dedicated 24-scenario SIM-06/SIM-07 matrix

| # | Scenario | Test |
|---:|---|---|
| 1 | Missing M1 before a possible take-profit | `test_sim06_missing_m1_before_take_profit_is_data_gap_not_target` |
| 2 | Missing M1 before a possible stop-loss | `test_sim06_missing_m1_before_stop_loss_is_data_gap_not_stop` |
| 3 | Gap where stop and target were both possible | `test_sim06_gap_where_stop_and_target_were_both_possible_is_unresolved` |
| 4 | Last valid pre-gap candle preserved | `test_sim06_last_valid_pre_gap_candle_is_preserved` |
| 5 | First post-gap candle never the exit/last-valid mark | `test_sim06_first_post_gap_candle_is_not_the_exit_or_last_valid_mark` |
| 6 | Multiple valid candles preserve the latest | `test_sim06_multiple_valid_candles_preserve_the_latest_one` |
| 7 | Multiple gaps represented | `test_sim06_multiple_gaps_are_detected_and_represented` |
| 8 | Gap spanning UTC midnight | `test_sim06_gap_spanning_utc_midnight_is_structured_and_keeps_slot` |
| 9 | Incomplete future coverage vs internal gap | `test_sim06_incomplete_future_coverage_is_distinct_from_internal_gap` |
| 10 | Trusted market closure | `test_sim06_known_market_closure_uses_trusted_calendar_metadata` |
| 11 | Unknown closure never assumed | `test_sim06_unknown_closure_is_never_silently_assumed`, `test_sim06_calendar_without_trusted_source_is_rejected` |
| 12 | Unresolved stays unresolved in reports | `test_sim06_unresolved_trade_remains_in_reports_with_gap_evidence` |
| 13 | Unresolved occupies the one-position slot | `test_sim06_unresolved_trade_continues_to_occupy_the_one_position_slot` |
| 14 | Second trade cannot enter while unresolved | `test_sim06_unresolved_trade_continues_to_occupy_the_one_position_slot` |
| 15 | Excluded from resolved metrics | `test_sim06_unresolved_trades_are_excluded_from_resolved_metrics` |
| 16 | No fabricated realised P&L/equity | `test_sim06_unresolved_trade_creates_no_realised_pnl_or_equity_change` |
| 17 | Completed trade before a later gap stays completed | `test_sim06_completed_trade_before_a_later_gap_remains_completed` |
| 18 | Duplicate/out-of-order candles handled safely | `test_sim06_duplicate_and_out_of_order_candles_are_rejected_safely`, `test_data_gap_rejects_naive_detection_time` |
| 19 | Missing origin rejected | `test_sim07_missing_null_empty_and_invalid_origins_are_rejected_at_construction`, `test_sim07_wrapper_requires_an_explicit_origin_and_never_defaults_operational` |
| 20 | Null/empty/invalid origins rejected | same two tests, plus `test_sim07_forged_origin_is_rejected_by_the_engine` |
| 21 | Both valid origins preserved | `test_sim07_both_valid_origins_are_preserved_through_the_lifecycle`, `test_sim07_serialization_round_trip_preserves_origin_and_rejects_bad_payloads` |
| 22 | Deterministic serialization/digest | `test_sim06_report_serialization_and_digest_are_deterministic` |
| 23 | Replay produces the same outcomes/evidence | `test_sim06_replay_produces_the_same_trades_events_and_gap_evidence` |
| 24 | Post-gap price cannot leak into realised fields | `test_sim06_post_gap_price_never_leaks_into_a_realised_exit_field` |

Additional matrix/regression tests: `test_sim06_open_trade_reports_the_final_feed_bar_not_the_entry_bar`,
`test_sim06_expiry_before_a_later_gap_still_resolves`,
`test_sim06_expiry_inside_a_gap_is_conservatively_unresolved`,
`test_sim06_minimum_risk_boundary_and_no_recovery_sizing`,
`test_sim04_observed_exit_spread_is_not_replaced_by_the_entry_spread`,
`test_sim01_replayed_signal_cannot_create_a_second_trade`,
`test_sim05_stale_approval_equity_is_rejected_after_a_resolved_trade`.

## 4. Adversarial coverage

* Forged/altered market data: partial quote, swapped bid/ask, invalid OHLC,
  naive timestamp, duplicate bar, overlapping bar, mixed price basis, empty
  feed, missing forward bar, out-of-order feed.
* Signal abuse: malformed status/version/grade, duplicate identity, replayed
  intent, stale evaluation, unknown symbol, metadata mismatch, RR below 1:2.
* Risk abuse: no decision, rejected decision, wrong identity, stale approval,
  future approval, wrong currency, risk percent > 0.5%, volume above budget,
  minimum-lot overflow, off-grid volume, missing spread, spread/stop > 20%,
  forged/invalid origin.
* Ambiguity: stop and target in one bar → stop; gap through stop → open,
  worse-than-1R loss; unresolved end-of-data excluded from wins/losses/equity.
* Data gaps: missing candles before TP/SL/both, multiple gaps, midnight gap,
  incomplete coverage, trusted closure, uncovered/failing calendar, no
  calendar, post-gap leakage, gap-during-expiry.
* Portfolio: overlapping signal, sixth daily entry, two one-percent gap losses
  trigger the 2% lock, three losses trigger 30-minute cooldown.
* Determinism: same inputs in forward and reverse signal order, new engine,
  repeated runs — identical trades, events, rejections, gap evidence and
  digest.
* Safety: audit detects forbidden imports, system-clock reads and broker
  tokens; 13 protected hashes remain byte-identical.

## 5. Determinism evidence

`tools/trade_simulation_report.py` runs the same synthetic scenario twice and
writes `reports/SIMULATION_DETERMINISM_REPORT.txt`:

```
Trade Simulation Engine v1.0.3 - determinism check
result_digest=60b7049ad912a706165daf29f502ac897c629c5e1a574a3a8c99b9cc6ff96bf1
rerun_digest=60b7049ad912a706165daf29f502ac897c629c5e1a574a3a8c99b9cc6ff96bf1
trades=5 events=17 rejections=1
identical_trades_events_rejections=True
```

No clock is read by `app/simulation`; the audit enforces
`datetime.now|utcnow|time.time` absence. Event and trade IDs are deterministic
hashes of identity fields, and the digest includes gap evidence, last price and
unrealised P&L and approval provenance.

## 6. Synthetic report

`reports/SIMULATION_SYNTHETIC_REPORT.md` (machine copy:
`reports/simulation_synthetic_report.json`):

* 6 signals received, 1 rejected (`DUPLICATE_SIGNAL`), 5 entries, 4 resolved,
  1 unresolved (`OPEN`, incomplete future coverage, unrealised −0.05R).
* 2 wins / 2 losses / 0 breakeven; win rate 0.5.
* Gross net P&L 18.7050, expectancy 0.53625R, profit factor 2.1289.
* Spread-adjusted net P&L 18.4000, expectancy 0.50000R, profit factor 2.0.
* Max drawdown 2R; max consecutive losses 2; average reward/risk 2.0.
* Fully adjusted tier **UNAVAILABLE** (commission, swap, slippage absent).
* Spread sensitivity expectancy: 0.50000R (1x), 0.46375R (2x), 0.42750R (3x).
* Approval origins: 5 × `RESEARCH_SYNTHETIC`.

This is synthetic/hypothetical data. It is **not** evidence of profitability,
real-market frequency or production readiness. The unresolved trade is excluded
from the by-symbol/by-strategy/by-regime resolved tables.

## 7. Clean extraction

The standalone ZIP was extracted into a separate clean temporary directory and
re-verified there, not merely in the working copy.

| Check | Result |
|---|---|
| `unzip -t` | exit 0; no errors detected |
| Archive entries | 199 |
| `shasum -a 256 -c SIMULATION_PACKAGE_SHA256.txt` | exit 0; **198 OK, 0 failures** |
| Archive vs manifest | 199 expected = 199 actual; no missing or unexpected entries |
| `python3 -m pytest tests/simulation -q -ra` | exit 0; **139 passed** |
| `python3 -m pytest -q -ra` | exit 0; **773 passed** |
| `python3 tools/trade_simulation_report.py` | exit 0; digest `60b7049ad912a706165daf29f502ac897c629c5e1a574a3a8c99b9cc6ff96bf1` |

The ZIP SHA-256 and exact byte size are reported with the delivery; a hash
cannot be embedded inside the archive it hashes.

## 8. What was not tested

* No broker/MT5/Demo/live execution exists to test.
* No real bid/ask history, commission, swap or realised-slippage feed is
  available; those costs remain `UNAVAILABLE`.
* No persistent store was introduced, by design; restart is modeled as a fresh
  engine over identical inputs.
* No screenshot/GUI test; the module is headless.
* The full Foundation documentation/revision audits cannot run inside the
  standalone simulation package because their source tree is not packaged.
