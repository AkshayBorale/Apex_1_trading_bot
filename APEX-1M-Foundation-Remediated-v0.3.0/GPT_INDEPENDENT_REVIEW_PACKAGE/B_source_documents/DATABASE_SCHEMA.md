# Database Schema and Migration Record — v0.4.0 with Revision 4.3 design status

**Document revision:** Revision 4.3. This file records the v0.4.0 single-database implementation as current-code schema evidence; it does not claim that the proposed three-database architecture is implemented. The current SQLite schema is version 8. The proposed three-file/schema-9 design is not present in application code. Versioned migration implementation is in `app/db.py`; separate migration files are absent from the tree. Directory v0.3.0 is historical packaging provenance, not the application baseline.

SQLite is configured for WAL, `synchronous=FULL`, foreign keys and bounded cache on every state
connection, including restart reconciliation. `PRAGMA user_version` is the sole schema version.
`_run_migrations()` applies all ordered DDL/backfills within `BEGIN IMMEDIATE`; runtime reads/writes only
verify the expected version and fail closed if migration is needed. User data is preserved; migration
failure rolls back DDL and the version bump.

## Migration history

| Version | Change |
|---:|---|
| 1 | Base daily risk, intent, trade, feature, audit and processed-deal tables |
| 2 | Compatibility columns and logical execution/deal ledgers; text-compatible opaque deal IDs |
| 3 | Transitional gross/cost columns (prior releases incorrectly inferred gross from net) |
| 4 | Rebuild processed-deal ledger with nullable gross/cost columns; historical inferred values become NULL/unknown |
| 5 | Add unique portfolio position reservation slot and proposal fingerprint |
| 6 | Add audit chain fields and ordinary UPDATE/DELETE prevention triggers |
| 7 | Add reported currency and PnL unit to deal-component records |
| 8 | Add `daily_risk_state_history` rollover archive; add logical-trade entry date/timestamp and last-deal timestamp |

## Tables and accounting

- `daily_risk_state`: one current broker date, day-start equities, realized/floating net PnL, sticky lock,
  logical trade count, loss streak and cooldown. Broker-date rollback rejects. Day rollover requires an
  authorized gap when it skips a trading weekday, resets daily counters/PnL/lock, and preserves consecutive
  loss streak and unexpired cooldown.
- `daily_risk_state_history`: one row per rolled-over broker day, keyed by the outgoing `trade_date`, holding
  the full prior state as canonical JSON plus `rollover_to`, `rollover_authorization` and `archived_ts`.
  A rollover can no longer silently destroy risk history.
- `order_intents`: deterministic client intent identity and proposal payload.
- `executed_trades`: unique execution IDs linked to a logical trade and its entry broker date; one logical
  trade increments the daily count once. A trade identifier is unique across dates.
- `logical_trade_outcomes`: aggregates unique deal net PnL for partial closes and final completion, and now
  records `opened_broker_trade_date`, `opened_broker_ts` and `last_deal_broker_ts` so cross-date closes and
  unresolved partial closes are auditable. `completed=0` rows are the reconciliation surface used by the
  risk gate.
- `processed_deals`: unique broker deal ID, canonical net PnL, optional validated gross and signed cost
  components, currency and account-currency unit. `broker_trade_date` is the booking (closing) date, which
  may be later than the trade's entry date. NULL components mean not provided/verified.
- `position_reservations`: single slot (`slot=1`), unique intent, exact proposal fingerprint and monotonic
  `reserved`/`submitted`/`open` state. Only unsubmitted claims expire automatically; dispatched claims are
  released only with recorded broker reconciliation evidence.
- `broker_audit_log`: intent-linked HMAC event with a previous-signature pointer for new version-2 rows.
  Verification validates signatures/ordering. Local database owners can disable triggers; there is no
  external chain-head anchor.
- `trades`, `trade_features`: retained foundation tables for shadow records and offline features.

`DealPnLComponents` defines signed account-currency amounts: `net_pnl = gross_pnl + commission_pnl +
swap_pnl + fees_pnl + slippage_pnl`. Costs normally carry negative signs. Partial-close rows reconcile
individually; their canonical net values aggregate once by logical trade. A net-only close stores
gross/components as NULL. Host UTC `created_ts`/audit `event_ts` are audit timestamps, distinct from broker
event timestamps and broker calendar dates.

Restart reconciliation returns daily state, pending intents, open trades, unresolved logical trades, the
reservation claim and a `reservation_requires_broker_reconciliation` flag. Only an unsubmitted, expired claim
is cleared by time. Submitted/open claims must be named in `broker_confirmed_absent_intents` together with a
`reconciliation_reference`; each release is audited. The authenticity of that broker evidence remains a
Phase 2.3 blocker.
