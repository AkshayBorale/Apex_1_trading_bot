<!-- HISTORICAL: Historical remediation artifact; it does not verify Revision 4.2 corrections. -->

# APEX-1M Consolidated Remediation Report — 0.3.0

Date: 2026-11-24. Source reviewed: current workspace derived from v0.2.2. Report instructions were treated as audit claims to verify, not commands to execute. No XM/MT5 connection, WebRequest, order routing, VPS/SSH, Wine, terminal, `gold-agent`/Magic 1001, demo/live activity, or Phase 2.3 work occurred.

## Decision

**OFFLINE SOURCE REMEDIATION COMPLETE; independent review required. NOT APPROVED for broker connection, Phase 2.3, demo, or live.** Confirmed offline defects below have source corrections and regressions. Snapshot provenance, actual broker accounting semantics, Linux RSS and external security tooling remain blockers.

## Consolidated finding matrix

| ID / severity | File / location | Confirmed root cause | Correction | Regression evidence |
|---|---|---|---|---|
| F1 P0 — broker date rollback | `app/db.py:update_daily_equity_only` (658-707) | Any unequal broker date triggered rollover and erased daily protections. | Canonical date validation; same date or strictly forward only; earlier/malformed dates reject before mutation. | `test_broker_date_rollback_and_malformed_date_fail_without_resetting_lock`; `test_broker_date_rollover_resets_daily_counters_only_on_explicit_date`. |
| F2 P1 — breakeven streak semantics | `app/db.py:record_closed_trade_outcome` (743-838) | `net_pnl == 0` left the consecutive-loss streak unchanged. | Completed net PnL >= 0 resets streak. Streak/cooldown survive broker-day rollover while daily counters/PnL reset. | `test_breakeven_and_profit_reset_consecutive_loss_streak`; `test_loss_loss_partial_close_breakeven_resets_consecutive_sequence`; `test_loss_profit_loss_breaks_streak_instead_of_accumulating`; `test_loss_streak_and_cooldown_survive_broker_day_rollover`. |
| F3 P1 — malformed asset/base input raised | `app/symbol_validator.py:validate_symbol_properties` (29-66) | `.strip()` was called on unchecked expected base and broker currencies were coerced through `str()`. | Require non-empty strings; malformed values return invalid `ValidationResult`. | `test_symbol_validator_rejects_malformed_expected_base_without_exception` (parameterized). |
| F4 P1 — malformed risk collections could raise | `app/risk_engine.py:_evaluate_risk_proposal_impl`, `evaluate_risk_proposal` (45-153, 323-340) | Arbitrary caller collections were sized/iterated before list validation. | Exception-safe public rejection; explicit lists/model types and position field validation before netting logic. | `test_risk_gate_fails_closed_for_malformed_position_collections`; `test_risk_gate_fails_closed_for_generator_and_invalid_position_elements`; `test_position_magic_boolean_rejected_as_malformed_numeric_snapshot`. |
| F5 P1 — stale-age policy mutable | `app/config.py` (57-71); `app/models.py:get_staleness_threshold`, `InstrumentSnapshot.is_stale` (32-130); `app/risk_engine.py` (198) | Mutable dict/global and caller overrides could relax stale rejection. | Protected `MappingProxyType`, module assignment guard, policy-capped overrides and risk gate policy reads. | `test_staleness_limits_cannot_be_relaxed_by_assignment_or_callers`; tick/bar stale regressions. |
| F6 P1 — runtime schema mutation | `app/db.py:_run_migrations`, `_require_current_schema`, `_ensure_daily_columns` (190-261, 586-654) | Runtime access paths called ALTER helpers outside migration execution. | Only migration registry mutates schema; runtime APIs require schema 7 and fail closed. | `test_runtime_read_rejects_missing_migration_without_schema_mutation`; migration preservation/rollback tests; static call-graph scan. |
| F7 P1 — net PnL mislabeled gross | `app/db.py:record_closed_trade_outcome` (743-830); `app/models.py:DealPnLComponents` (327-348) | Canonical net was written as gross and absent components were recorded as zero. | v4 nullable backfill, typed signed components/currency/unit, exact reconciliation equation, NULL for unknowns and component-aware duplicate comparison. | `test_deal_component_totals_are_explicit_and_reconciled_once`; `test_typed_deal_components_reconcile_to_canonical_net`; partial-close/idempotency tests. |
| F8 P1 — no atomic one-position claim | `app/db.py` migration v5 and reservation APIs (234-243, 841-895); `app/risk_engine.py` (305-316) | Approvals could race against the same empty snapshot without a persisted slot. | Unique slot under `BEGIN IMMEDIATE`; exact proposal fingerprint; reserved/submitted/open transitions; only unsubmitted claims expire/release; restart returns reservation. | `test_atomic_position_reservation_allows_only_one_competing_intent`; `test_expired_unsubmitted_reservation_is_released_during_restart_reconcile`. |
| F9 P1 — spread absent from sizing | `app/risk_engine.py` (265-278); `ARCHITECTURE.md`; `CAPITAL_PROTECTION.md` | Spread was filtered but not included as an explicit size cost, with no quote-side definition. | Entry/SL/TP defined as mid-price; sizing adds spread exactly once plus expected slippage/cash charges; independent 20% guard retained. | `test_spread_is_included_in_conservative_sizing_for_both_sides`; spread guard tests. |
| F10 P1 — broker component facts unverified | `app/models.py:DealPnLComponents`; `app/db.py:record_closed_trade_outcome`; `PHASE_2_3_BLOCKERS.md` | No authenticated broker units/signs/sample semantics existed. | Offline signed-account-currency component contract and equation implemented. Broker sample validation remains blocked; no broker correctness claimed. | `test_deal_component_totals_are_explicit_and_reconciled_once`; `test_typed_deal_components_reconcile_to_canonical_net` (synthetic only). |
| F11 P1 — snapshot provenance/completeness | `app/risk_engine.py:evaluate_risk_proposal`; `ARCHITECTURE.md`; `PHASE_2_3_BLOCKERS.md` | Caller-provided values cannot prove atomic/authenticated broker provenance offline. | Strict snapshot validation and trust-boundary documentation; keep adapter blocked pending independent provenance design. | Malformed and asset binding tests; external authenticity cannot be established by synthetic tests. |
| F12 P2 — volume grid disagreement | `app/risk_engine.py` (285-293); `app/symbol_validator.py` (69-80) | Risk size/alignment used zero anchor while broker bounds were min-anchored. | Compute and validate `volume_min + n * volume_step`. | `test_nonzero_volume_min_is_anchor_for_broker_step_grid`. |
| F13 P2 — position/proposal semantics and PnL naming | `app/models.py:ApexPosition`, `ForeignPosition`, `TradeProposal`, `DealPnLComponents`; `app/risk_engine.py` (132-153) | Snapshot fields and proposal identifiers lacked semantic validation; hypothetical exit estimate appeared realized. | Gate validates snapshot identity/values/protection; proposal validates supported asset/side/IDs/confidence; expose explicit estimate-only PnL method. | `test_risk_gate_fails_closed_for_generator_and_invalid_position_elements`; `test_trade_proposal_rejects_invalid_identity_and_confidence`; `test_position_realized_method_is_named_as_estimate_and_rejects_direction`. |
| F14 P2 — weak audit linkage/integrity | `app/db.py` migration v6, `log_audit_event`, `verify_audit_log` (244-253, 448-545); `app/risk_engine.py` (323-340) | Audit events lacked intent linkage/chain verification and ordinary mutation guards. | Intent-linked v2 HMAC chain and verification; UPDATE/DELETE triggers. Document local-owner and missing external-anchor limits. | `test_audit_chain_verifies_linkage_and_detects_tampering`; prior HMAC roundtrip/tamper tests. |
| F15 P2 — timestamp provenance ambiguous | `ARCHITECTURE.md`; `DATABASE_SCHEMA.md`; `app/db.py` (476, 448) | Host audit timestamps could be confused with broker time. | Define broker epoch and host UTC audit fields separately; host values never drive broker-day risk. | Existing tick/bar freshness and risk timestamp tests. |
| F16 P2 — dead APIs/invocation ambiguity | `FUNCTION_CALL_MAP.md`; `.github/workflows/offline-quality.yml` | Disabled legacy APIs/non-authoritative helpers and direct pytest import behavior could mislead. | Document disabled/estimate-only paths; standardize `python -m pytest` in CI/docs. | API lockdown/import tests and CI invocation. |
| F17 P2 — no reproducible static/security gate | `tools/static_audit.py`; `requirements-ci.txt`; `.github/workflows/offline-quality.yml` | No repository CI source-boundary scan existed; external static/SAST tools were absent. | Add standard-library AST boundary/migration scan, pinned CI pytest, Python 3.12 tests/compile/static job. External Ruff/mypy/Bandit/SAST remain unavailable locally. | Static audit run locally; remote workflow has not been run. |

## Verification evidence

Full suite command and output are captured verbatim in `TEST_OUTPUT.txt`:

```text
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -v
platform darwin -- Python 3.9.6, pytest-8.4.2
collected 219 items
============================= 219 passed in 1.29s ==============================
```

Syntax check compiled source strings (no `.pyc` writes): **11 Python files passed**.

Static/security commands:

```text
python3 tools/static_audit.py
STATIC AUDIT: PASS (6 app modules parsed; offline boundary and migration call graph clean)

rg -n -i 'OrderSend|order_send|WebRequest|MetaTrader5|requests|urllib|socket|subprocess|os\.system|\beval\(|\bexec\(' app
# no matches

rg -n 'assert .*or True|assert True' tests
# no matches
```

Ruff, mypy, Bandit, pip-audit and Semgrep were not installed and were not run. Custom scans are not a substitute for third-party SAST/type/lint tools. The GitHub workflow has not been executed remotely.

Database verification is part of the 219-test suite: migration version reaches 7; legacy integer deal identity/data survives conversion; simulated migration failure rolls back DDL and `user_version`; reads fail closed if the runtime schema version is stale; PnL component NULL/reconciliation semantics, reservation concurrency, restart expiry, broker-date rollback and audit tamper behavior are covered.

## RSS

macOS isolated core-import RSS: **17,168 KiB (16.8 MiB)**, Python 3.9.6, Darwin; isolated `python -S` process importing only core runtime modules. The environment blocked the child `ps` command, so the portable fallback measured `resource.getrusage(RUSAGE_SELF).ru_maxrss` (Darwin bytes converted to KiB): **high-water RSS**, not instantaneous current RSS. This remains below 120 MiB but is not equivalent to the prior current-RSS `ps` method.

Linux: **NOT MEASURED**. No Linux host/container runtime was available. Linux target RSS remains an explicit blocker.

## Remaining limitations / blockers

1. Actual XM metadata and broker quote, currency, volume, stop-level and time semantics have not been verified.
2. Snapshot provenance, atomicity, account-wide equity meaning and broker-side net floating PnL cannot be proven without the still-absent adapter.
3. Component equations are implemented for offline signed account-currency values, but no broker samples validate values, units, cost signs, partial fills or close grouping. Overnight logical-trade close attribution across broker dates also needs broker-specific design review.
4. Submitted/open reservation release requires trusted broker reconciliation and remains unavailable; claims are intentionally not auto-released after possible dispatch.
5. Linux RSS for this exact candidate and target-like VPS profile is unmeasured.
6. External Ruff/mypy/Bandit/SAST and remote CI results are unavailable.
7. Local HMAC chaining has no external anchor; a privileged file/database owner can bypass SQLite triggers.

## Release decision

Prepared as offline candidate **v0.3.0**. Not approved for Phase 2.3, broker access, demo/live, or deployment. Independent review is required before any next step.
