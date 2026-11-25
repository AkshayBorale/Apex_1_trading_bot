> **Historical document.** Original report preserved. Historical v0.4.0 code remediation record; it does not verify Revision 4.3 documentation arithmetic, trust claims, or future architecture.

# APEX-1M v0.4.0 — Consolidated Remediation Report

Status: **OFFLINE RELEASE CANDIDATE for independent review. Phase 2.3 remains BLOCKED.**

This release closes all nine confirmed findings from the independent adversarial audit of v0.3.0 in a
single remediation cycle. No finding was deferred, and no release boundary other than v0.4.0 was used.

## Scope and hard constraints observed

- `SHADOW_SIM` remains the only permitted execution mode; `get_execution_mode()` and
  `is_live_account_blocked()` are unchanged and a `REAL` account mode is still structurally rejected.
- APEX Magic `2002` is unchanged. No `OrderSend`/`order_send`/`WebRequest`, no broker adapter, no network
  client, no XM/MT5 access, no VPS/SSH/Wine, and no change to `gold-agent` / `XM_Agent_Bridge` (Magic 1001).
- Every existing capital-protection limit is preserved: 0.5% per trade, 2.0% account-wide and
  APEX-isolated daily locks, one concurrent APEX position, five executed logical trades per broker day,
  three-loss / 30-minute cooldown, spread guard 0.20, mandatory broker-side SL and TP, no martingale.
- No existing test was deleted, skipped or relaxed. One test that asserted the defective behaviour
  (cross-date close rejection) was corrected to assert the fixed behaviour; two tests that pinned the
  schema version literal were advanced from 7 to 8 by the required migration.

## Finding matrix

| ID | Severity | v0.3.0 behaviour (probe) | Root cause | v0.4.0 fix | Regression tests |
|---|---|---|---|---|---|
| P1-1 | P1 | A position opened on broker date D1 could not be closed on D2; both dates raised | `record_closed_trade_outcome` required `executed_trades.broker_trade_date == closing date` and required a daily-state row for the closing date only | Closing deals resolve the logical trade by `trade_id` regardless of entry date, must not predate the entry date, and book realized net PnL against the closing broker date. `logical_trade_outcomes` now stores entry provenance. `app/db.py:860-960` | `test_overnight_close_books_against_the_closing_broker_date`, `test_overnight_partial_closes_aggregate_across_dates`, `test_close_deal_cannot_predate_the_recorded_entry`, `test_orphan_close_deals_are_rejected_and_overnight_closes_book_on_close_date` |
| P1-2 | P1 | A `submitted` reservation blocked the single slot permanently; restart reconciliation could only report it | No supported release path existed for a dispatched claim; only `reserved` claims could expire | New evidence-gated, audit-linked release API `release_reservation_after_reconciliation` plus restart support via `broker_confirmed_absent_intents` + `reconciliation_reference`. Time alone still never frees a dispatched claim. `app/db.py:1018-1049`, `app/db.py:318-430` | `test_submitted_claim_requires_evidence_and_releases_atomically`, `test_only_dispatched_claims_go_through_reconciliation`, `test_restart_reconciliation_releases_broker_confirmed_absent_claims`, `test_concurrent_reconciliation_releases_the_claim_exactly_once` |
| P2-1 | P2 | SELL `pnl_realized_estimate()` applied the BUY `(exit - entry)` direction to a short. Measured on the preserved v0.3.0 tree at the release-probe geometry (0.10 lot, contract 100, open 2000.0, SL 2010.0, TP 1980.0) it returned `+100.0` at the nearer SL where the true result is `-100.0`; its TP branch computed `-200.0` for an exit at TP 1980.0 where the true result is `+200.0` (both signs inverted) | SELL branch reused the BUY `(exit - entry)` formula | SELL now uses `(open - exit)` for the nearer SL/TP and rejects malformed protection geometry. `app/models.py:177-210` | `test_sell_realized_estimate_has_the_correct_sign`, `test_realized_estimate_rejects_malformed_protection_geometry` |
| P2-2 | P2 | `apex_day_start_equity=1e9` with floating `-1,000,000` was approved (0.1% computed drawdown) | Day-start denominators were persisted/read without any plausibility relationship to observed equity | Rollover write and risk-gate read both require `0 < apex_day_start <= account_day_start` and account day-start within a protected 50% band of observed equity; APEX allocation cannot jump beyond that band at rollover. `app/db.py:754-838`, `app/risk_engine.py:230-240` | `test_inflated_apex_day_start_equity_is_rejected_at_rollover`, `test_inflated_account_day_start_equity_is_rejected_at_rollover`, `test_persisted_denominator_tampering_is_rejected_by_the_risk_gate`, `test_apex_allocation_cannot_jump_at_rollover` |
| P2-3 | P2 | Forward `broker_trade_date=2026-01-07` cleared a lock taken on `2026-01-05` | Any strictly forward date was accepted as a new day, so a caller could skip a trading day and reset the lock/counters | Unauthorized rollover may skip weekend days only and is bounded; any weekday gap requires an explicit `rollover_authorization`, and every rollover archives the outgoing day verbatim. `app/db.py:719-752` | `test_forward_date_cannot_skip_a_trading_weekday_to_clear_the_lock`, `test_weekend_rollover_is_allowed_without_authorization`, `test_authorized_gap_rollover_is_recorded_and_archives_the_outgoing_day`, `test_absurd_forward_date_is_rejected_without_authorization` |
| P2-4 | P2 | Five trades with `is_trade_complete=False` left `loss_streak=0`, disarming the 3-loss breaker | Streak used completed outcomes only, and unresolved partial closes were invisible to the risk gate | Unresolved partial closes are now returned by state, counted toward the streak breaker when net-negative, and block new entries once they exceed the 900-second reconciliation window or cross a broker date. `app/risk_engine.py:252-274`, `app/db.py:1051-1059` | `test_incomplete_losing_deals_cannot_disarm_the_streak_breaker`, `test_stale_partial_close_blocks_new_entries`, `test_unresolved_outcome_from_an_earlier_date_blocks_entries` |
| P2-5 | P2 | A positional `db_path` produced `approved=True` with **zero** audit rows | The audit writer read `kwargs.get("db_path")`, which is `None` for positional calls | `evaluate_risk_proposal` binds the actual call signature, and the gate itself refuses to run without an explicit database target. `app/risk_engine.py:86-93`, `app/risk_engine.py:364-384` | `test_positional_db_path_approval_writes_exactly_one_audit_row`, `test_approval_without_a_db_path_is_refused` |
| P2-6 | P2 | `entry=2000.003, sl=1990.003, tp=2020.003` was approved with `tick_size=0.01` | No price-grid validation; only `stops_level` distance was enforced | Entry, SL and TP must align to the broker-supplied `tick_size` grid. `app/risk_engine.py:298-306` | `test_off_tick_entry_sl_and_tp_are_rejected`, `test_on_tick_prices_are_still_approved` |
| P2-7 | P2 | Restart reconciliation opened a connection without `PRAGMA foreign_keys=ON` | The function hand-rolled a partial connection instead of the hardened factory | Reconciliation now uses `get_connection`, inheriting WAL, `synchronous=FULL`, foreign keys and the bounded cache. `app/db.py:345` | `test_restart_reconciliation_connection_is_hardened`, `test_restart_reconciliation_enforces_declared_foreign_keys` |

## Schema v8

`PRAGMA user_version` advances 7 → 8 inside `_run_migrations` (`app/db.py:263-290`):

- New `daily_risk_state_history` table: one immutable row per rolled-over broker day (`state_json`,
  `rollover_to`, `rollover_authorization`, `archived_ts`).
- `logical_trade_outcomes` gains `opened_broker_trade_date`, `opened_broker_ts`, `last_deal_broker_ts`;
  existing rows are backfilled from `executed_trades` where provable.

Migration remains ordered, transactional and rollback-safe; runtime paths still only verify the version.

## New protected policy constants

| Constant | Value | Purpose |
|---|---:|---|
| `MAX_FORWARD_DATE_SKIP_DAYS` | 7 | absolute bound on unauthorized forward rollover |
| `MAX_DAY_START_EQUITY_DEVIATION_RATIO` | 0.50 | plausibility band for day-start denominators |
| `UNRESOLVED_DEAL_MAX_AGE_SECONDS` | 900.0 | partial-close reconciliation window |

All three are immutable through `_ProtectedConfigModule`, exported in `app.config.__all__`, and covered by
`test_new_protected_constants_cannot_be_reassigned`.

## Behavioural changes reviewers should scrutinise

1. **A close booked on a broker date earlier than its entry date is refused**; a close booked later is
   accepted and booked on the closing date. A closed day is not reopened.
2. **A dispatched claim is never released by time.** Release requires a non-empty reconciliation
   reference, is audited as `RESERVATION_RECONCILED`, and is idempotent (exactly one releaser wins a race).
3. **Weekday rollover gaps require explicit authorization.** A daemon that was offline across weekdays must
   supply an `rollover_authorization` reference; the outgoing day is archived either way. A single
   consecutive-day advance (D → D+1) is not a gap and is still treated as a legitimate new broker day: it
   resets `trades_today`, the loss streak and the daily lock exactly as designed. The engine cannot
   distinguish a real rollover from a caller that simply reports tomorrow's date one day ahead, so trusted
   broker-date provenance remains a Phase 2.3 blocker rather than something this offline release can prove.
4. **`evaluate_risk_proposal` now requires an explicit `db_path`** (string or path-like). There is no
   implicit/default state target, so an approval can never be produced without an audit destination.
5. **Unresolved net-negative partial closes block new entries.** This is deliberately fail-closed: an
   unprovable outcome must not leave the loss-streak breaker disarmed. Completing the logical trade clears
   the condition.
6. The 50% day-start deviation band is a policy choice, not a broker fact; it is wide relative to the 2%
   daily limit and exists only to reject implausible denominators. It should be re-validated against real
   broker equity snapshots before any integration.

## Verification evidence (this candidate)

```text
python3 -m compileall -q app tests tools     -> OK
python3 tools/static_audit.py                -> STATIC AUDIT: PASS (6 app modules parsed)
python3 -m pytest -p no:cacheprovider -v     -> 247 passed
```

Original audit probes re-executed against v0.4.0:

```text
P1-1 overnight close booked on 2026-01-06 pnl= -12.0 streak= 1
P1-2 requires reconciliation: True / released after evidence: True / slot free: True
P2-1 geometry A (see "P2-1 probe reconciliation") SELL 0.10 lot, contract 100,
     open 2000.0, SL 2010.0 (+10.0), TP 1980.0 (-20.0):
     nearer-SL estimate: v0.4.0 -100.0  |  v0.3.0 +100.0  (sign inverted)
     TP-branch value for exit 1980.0: v0.4.0 +200.0  |  v0.3.0 -200.0  (sign inverted)
P2-2 blocked: APEX day-start equity cannot exceed account day-start equity
P2-3 blocked: broker_trade_date advance skips a trading weekday; ... | locked still 1
P2-4 five incomplete -100 deals -> 2% lock fires first; 5x -1.0 verified by regression gate
P2-5 positional db_path approved: True | audit rows: 1     (was 0 audit rows)
P2-5 no db_path: False | P0: explicit db_path is required for auditable state access
P2-6 off-tick: False | P0: entry price is not aligned to broker tick_size
P2-7 hardened ApexDB/restart connection foreign_keys: 1
```

Full verbose output: `TEST_OUTPUT.txt`. Per-file digests: `SHA256SUMS.txt`.

## P2-1 probe reconciliation (v0.3.0 audit probe vs release probe)

**The original v0.3.0 audit probe is not available, and this report does not present any value as its
output.** What is missing:

- `CODEX_INITIAL_AUDIT.md` (the v0.3.0 baseline audit) records the P2-1 *semantics* finding against
  `app/models.py:120-149` but contains **no numeric SELL measurement and no probe geometry** (lot size,
  contract size, open/SL/TP levels, commission/swap inputs).
- No probe script exists in the audited v0.3.0 tree (`/Users/akshayborale/Documents/apex-1m`); its `tools/`
  directory holds only `static_audit.py`.
- The baseline archive the audit names, `APEX-1M-Foundation-Patched.zip`, is not present on this host, so
  the audited snapshot cannot be re-derived from that artifact.

What *was* possible is direct measurement: the audited v0.3.0 source tree is still present and imports
cleanly (`SCHEMA_VERSION = 7`, defective SELL branch intact), so both versions were executed side by side on
this host, offline, read-only, with no broker access. Values below are measured, not estimated. Two
different geometries were measured and **must not be compared with each other** — they differ in SL/TP
distance and therefore select different branches.

**Geometry A — the release probe** (SELL, 0.10 lot, contract size 100, open 2000.0, SL 2010.0, TP 1980.0;
SL nearer at 10.0, TP at 20.0; no commission, no swap):

| Measurement | v0.3.0 (audited tree) | v0.4.0 (this candidate) | True result |
|---|---:|---:|---:|
| `pnl_realized_estimate()` (nearer = SL branch) | **+100.0** | **-100.0** | -100.0 |
| TP-branch value for an exit at TP 1980.0 | **-200.0** | **+200.0** | +200.0 |
| `pnl_current(2010.0)` reference (correct in both) | -100.0 | -100.0 | -100.0 |
| `pnl_current(1980.0)` reference (correct in both) | +200.0 | +200.0 | +200.0 |

With geometry A the function returns the SL branch, because the SL is nearer (10.0 < 20.0); the TP-branch
row is the value that branch yields for an exit at 1980.0, not the value geometry A returns.

**Geometry B — the regression-test geometry** (`test_sell_realized_estimate_has_the_correct_sign`, SELL,
0.10 lot, contract size 100, open 2000.0, SL 2030.0, TP 1990.0; TP nearer at 10.0, SL at 30.0):

| Measurement | v0.3.0 (audited tree) | v0.4.0 (this candidate) | True result |
|---|---:|---:|---:|
| `pnl_realized_estimate()` (nearer = TP branch) | **-100.0** | **+100.0** | +100.0 |

Geometry B is the only geometry in which the TP branch is actually selected, which is why it locks the win
case; geometry A locks the loss case. The two tables are separate measurements, not a before/after pair for
the same input, and their magnitudes are not interchangeable.

Reproduction (no file added to the package; run in each tree):

```sh
python3 - <<'PY'
from app.models import ApexPosition
p = ApexPosition(ticket=1, symbol="XAUUSD", direction="SELL", volume=0.10,
                 open_price=2000.0, sl=2010.0, tp=1980.0, contract_size=100.0)
print(p.pnl_realized_estimate(), p.pnl_current(2010.0), p.pnl_current(1980.0))
PY
```

## Residual limitations (unchanged blockers)

- Broker snapshot authenticity, atomic account/position capture, real symbol metadata, and real
  commission/swap/fee/slippage units remain unverified; the caller still supplies all broker context.
- Trusted broker-date provenance remains unverified. A single consecutive-day date advance is a legitimate
  new day that clears the daily lock, and only multi-weekday gaps require authorization, so a caller that
  reports a false next-day date would still reset the daily counters and lock.
- The audit chain head is not externally anchored; a privileged local operator can still disable triggers
  or read the HMAC key.
- Linux RSS for this exact candidate has not been measured on this host.
- External tools (Ruff, mypy, Bandit, pip-audit, Semgrep) were unavailable and were not run.
- No execution layer exists: an approval still means "approved", never "sent".

These are documented in `PHASE_2_3_BLOCKERS.md`; Phase 2.3 is not started.
