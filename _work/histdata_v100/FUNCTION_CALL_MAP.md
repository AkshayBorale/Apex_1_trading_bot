# Function Call Map — v0.4.0 Offline Baseline (Revision 4.3 audit note)

> **Trust limitation:** This maps current local code calls, not authenticated broker flows. Inputs are caller supplied. `reconciliation_reference` and `rollover_authorization` are strings checked for presence/format; neither proves broker evidence or authorizes a safe reset/release. The application uses one SQLite database, not the proposed three-file architecture. See `MASTER_AUDIT_FINDINGS.md` and `MASTER_BLOCKER_REGISTER.md`.

- `app.symbol_validator.validate_symbol_properties`: validates exact supplied broker symbol identity,
  canonical asset base, numeric contract/tick/volume properties, trade mode and currency.
- `app.risk_engine.evaluate_risk_proposal`: public exception-safe fail-closed API. Binds the actual call
  signature (positional or keyword `db_path`), refuses to approve without an explicit database target, calls
  the internal risk gate and writes an intent-linked audit decision.
- `app.risk_engine._evaluate_risk_proposal_impl` (internal): reads persisted daily state and unresolved
  logical trades, verifies the daily lock and denominator plausibility, applies the hierarchical limits,
  counts pending losses toward the streak breaker, enforces tick-grid/SL/TP geometry, computes
  spread/cost-aware 0.5% sizing on the volume-min anchored grid, atomically reserves the one portfolio slot,
  then returns approval only.
- `app.db.update_daily_equity_only`: same-date update, caller-supplied strict forward broker-day rollover,
  weekend-only gaps without a string and any weekday gap with a non-empty `rollover_authorization`,
  denominator plausibility bounds, day archive and lock persistence; rejects rollback. Date authenticity and
  truth of the string are not verified. It never alters schema.
- `app.db._validate_rollover_gap`: rejects a forward jump that skips a trading weekday unless a non-empty
  caller string is supplied, and bounds unauthorized gaps; does not validate source authority.
- `app.db._archive_daily_state`: writes the outgoing day verbatim to `daily_risk_state_history`.
- `app.db.record_executed_trade`: unique execution ID and one count per logical trade under
  `BEGIN IMMEDIATE`.
- `app.db.record_closed_trade_outcome`: resolves the logical trade by `trade_id` regardless of entry date,
  rejects a close that predates the entry, validates deal idempotency and optional typed signed component
  reconciliation, books the net on the closing broker date and updates the streak only on completion.
- `app.db.reserve_apex_position`, `transition_position_reservation`, `release_unsubmitted_reservation`:
  single-slot atomic claim, monotonic submitted/open state, safe unsubmitted release.
- `app.db.release_reservation_after_reconciliation`: evidence-gated, audit-linked release of a
  submitted/open claim; time alone never releases a dispatched claim.
- `app.db.get_unresolved_logical_trades`: reconciliation surface for logical trades whose partial closing
  deals are not complete.
- `app.db.reconcile_on_restart`: returns persisted risk state, pending intents/open trades, unresolved
  logical trades, reservation state and a `reservation_requires_broker_reconciliation` flag; expires only
  reserved claims with a supplied broker timestamp and releases only explicitly broker-confirmed-absent
  dispatched claims with a reconciliation reference.
- `app.db.log_audit_event`, `verify_audit_log`: intent-linked chained HMAC audit append and verification.
- `app.db._run_migrations`: sole migration registry through schema version 8. Runtime helpers only check
  the current version.

There is no broker adapter or order-send function. `ApexPosition.pnl_realized_estimate()` is a hypothetical
nearer-SL/TP simulation with direction-correct signs and is not daily accounting input; the deprecated alias
preserves compatibility only.
