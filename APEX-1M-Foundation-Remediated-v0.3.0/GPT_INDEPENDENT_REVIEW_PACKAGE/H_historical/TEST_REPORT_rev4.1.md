# APEX-1M Test Report — 0.4.0

Complete verbose output is included in `TEST_OUTPUT.txt`.

## Full suite

Command: `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -v`

```text
platform darwin -- Python 3.9.6, pytest-8.4.2
collected 247 items
============================= 247 passed in 1.74s ==============================
```

219 of these are the pre-existing v0.3.0 regressions, unmodified except for one test corrected to assert the
fixed cross-date close behaviour and two schema-version literals advanced 7 → 8. 28 new tests in
`tests/test_v040_remediation_regressions.py` cover the nine confirmed audit findings:

| Finding | New regression tests |
|---|---|
| P1-1 overnight close | `test_overnight_close_books_against_the_closing_broker_date`, `test_overnight_partial_closes_aggregate_across_dates`, `test_close_deal_cannot_predate_the_recorded_entry` |
| P1-2 reservation deadlock | `test_submitted_claim_requires_evidence_and_releases_atomically`, `test_only_dispatched_claims_go_through_reconciliation`, `test_restart_reconciliation_releases_broker_confirmed_absent_claims`, `test_concurrent_reconciliation_releases_the_claim_exactly_once` |
| P2-1 SELL estimate sign | `test_sell_realized_estimate_has_the_correct_sign`, `test_realized_estimate_rejects_malformed_protection_geometry` |
| P2-2 missing (denominator) | `test_inflated_apex_day_start_equity_is_rejected_at_rollover`, `test_inflated_account_day_start_equity_is_rejected_at_rollover`, `test_persisted_denominator_tampering_is_rejected_by_the_risk_gate`, `test_apex_allocation_cannot_jump_at_rollover` |
| P2-3 forward-date reset | `test_forward_date_cannot_skip_a_trading_weekday_to_clear_the_lock`, `test_weekend_rollover_is_allowed_without_authorization`, `test_authorized_gap_rollover_is_recorded_and_archives_the_outgoing_day`, `test_absurd_forward_date_is_rejected_without_authorization` |
| P2-4 incomplete-deal streak | `test_incomplete_losing_deals_cannot_disarm_the_streak_breaker`, `test_stale_partial_close_blocks_new_entries`, `test_unresolved_outcome_from_an_earlier_date_blocks_entries` |
| P2-5 positional `db_path` | `test_positional_db_path_approval_writes_exactly_one_audit_row`, `test_approval_without_a_db_path_is_refused` |
| P2-6 tick alignment | `test_off_tick_entry_sl_and_tp_are_rejected`, `test_on_tick_prices_are_still_approved` |
| P2-7 FK pragma gap | `test_restart_reconciliation_connection_is_hardened`, `test_restart_reconciliation_enforces_declared_foreign_keys` |
| supporting | `test_new_protected_constants_cannot_be_reassigned`, `test_release_audit_events_keep_the_chain_verifiable` |

## Syntax/static/security

- `python3 -m compileall -q app tests tools`: OK.
- `python3 tools/static_audit.py`: `STATIC AUDIT: PASS (6 app modules parsed; offline boundary and migration
  call graph clean)`.
- Source scans found no app order routing/network/MT5/optional-ML implementation and no vacuous test
  assertions.
- Ruff, mypy, Bandit, pip-audit and Semgrep were unavailable and not run; remote CI has not been run.

## RSS

macOS Darwin, Python 3.9.6: **13.08 MiB** (`ru_maxrss` 13,713,408 bytes) for a fresh `python -S` interpreter
importing the core modules; under the 120 MiB target. This is a process high-water RSS measurement, not
instantaneous current RSS.

Linux: **not measured** for this source. No Linux host/container runtime was available; this remains a
blocker.

## Database migration checks

Current schema is version 8. The suite verifies migration from a legacy v1 database (integer deal IDs become
text, data preserved, version 8), transactional rollback on a deliberate migration failure (schema and
version unchanged), fail-closed reads under an old schema without runtime DDL, and v8 column/table presence.
New coverage: the rollover archive row content (`locked`, `trades_today` in `state_json`, `rollover_to`,
`rollover_authorization`) and logical-trade entry-date backfill/provenance.
