# APEX-1M Architecture — Revision 4.2 design addendum (v0.4.0 offline code remains unchanged)

**Current document revision:** Revision 4.2 (2026-11-25). Architecture statements below describe v0.4.0 implementation only where explicitly labelled; the three-database design, writer ownership and backup protocol remain `[DESIGN]`, unimplemented and G1-blocked. The authoritative topology is in `deliverables/stage-a/src/part3.md` §5.1.1.

## Operating boundary

This package contains an offline proposal approval engine, SQLite state, and synthetic tests. It has no
MT5/XM adapter, network client, order send, or execution route. `SHADOW_SIM` is the only permitted mode. A
risk approval does not authorize sending an order; it atomically claims the single local portfolio slot for
a short pre-submission lease.

## Decision and reservation flow

A caller supplies a typed `TradeProposal`, an explicit `db_path`, explicit broker metadata and
account/position snapshots, all stamped in broker epoch seconds. There is no implicit database target and
no approval can be produced without an audit destination.

The gate checks persistent drawdown first; then validates input shape, supported asset/symbol binding,
freshness, trade count, loss cooldown, open positions, netting conflicts, SL/TP geometry, broker tick-grid
alignment, spread, estimated transaction costs, and the fixed risk cap. Approval is returned only after an
atomic SQLite reservation of slot 1 and an intent-linked audit row. The reservation fingerprint includes
asset, side, entry, SL, TP, volume, bar timestamp and playbook, so an intent ID reused with different
proposal data fails.

Reservation states are monotonic: `reserved` → `submitted` → `open`. A reserved, not-yet-submitted claim
expires on broker time after 30 seconds and may be released. Once marked submitted, time never frees it.
Release requires `release_reservation_after_reconciliation` (or restart reconciliation with
`broker_confirmed_absent_intents` and a `reconciliation_reference`): the caller must hold an authenticated
broker snapshot proving that no order, position or deal exists, and the release plus its evidence are
written to the append-only audit log in the same transaction. A timeout therefore cannot free a dispatched
claim, and a dispatched claim can no longer deadlock the slot.

## Risk and accounting

Daily state keys use canonical broker calendar dates. Same-day updates preserve counters and sticky locks;
only a strictly later date rolls daily equity/PnL/trade counters. Earlier or malformed dates reject without
changing state. The consecutive loss streak and its cooldown survive a day rollover. Breakeven and positive
completed logical trades reset the consecutive-loss streak. Close-deal PnL aggregates by logical trade and
unique deal ID.

A rollover may skip weekend days only, is bounded, and archives the outgoing day in
`daily_risk_state_history` before the row is replaced. A gap that skips any trading weekday requires an
explicit `rollover_authorization` reference, which is recorded with the archive. A caller therefore cannot
advance the broker date across a trading day to clear a lock or counters.

Closing deals resolve their logical trade by `trade_id` regardless of the entry date, so a position opened
on an earlier broker date books its realized net PnL on the closing date; a close that predates the entry
date is refused. An already closed broker day is not reopened.

Day-start denominators are risk-critical. Persisted `apex_day_start_equity` must not exceed
`account_day_start_equity`, and the account day-start must remain within a protected deviation band
(`MAX_DAY_START_EQUITY_DEVIATION_RATIO`, 50%) of observed equity at rollover and when read. The APEX
allocation cannot jump beyond the same band at rollover. This prevents an inflated denominator from masking
a breach; the real broker equity baseline remains a Phase 2.3 verification item.

Partial closes are not settled outcomes. Unresolved logical trades that are already net-negative count
toward the three-loss breaker, and unresolved partial closes older than
`UNRESOLVED_DEAL_MAX_AGE_SECONDS` (900s) or opened on an earlier broker date block new entries until the
logical trade is completed. A missing or false `is_trade_complete` flag therefore cannot leave the breaker
disarmed.

`DealPnLComponents` uses account-currency values and signed PnL effects:
`net = gross + commission + swap + fees + realized_slippage`. Costs are signed (normally negative); the sum
must reconcile exactly to canonical net. A canonical net-only deal stores component/gross columns as SQL
`NULL`, meaning unknown. Expected slippage and estimated transaction costs affect pre-trade sizing only;
they are not booked as realized PnL.

Proposal entry, SL and TP prices are represented on a mid-price basis and must align to the broker-supplied
`tick_size` grid. The conservative sizing distance is
`abs(entry_mid - SL_mid) + current_spread + expected_adverse_slippage`. The spread guard separately requires
`spread / stop_distance <= 0.20`. This convention intentionally includes spread once in sizing. A future
broker adapter must map quote-side bid/ask execution and stop triggers to this convention and prove broker
units before integration.

Broker `tick_broker_ts` is the quote timestamp. `completed_m1_bar_broker_ts` is the completed bar close
timestamp. Tick/account/position freshness limits are XAU 20s, BTC/ETH 15s; completed M1 bar age is at most
90s. These values are held in the protected config module. `created_ts` and audit `event_ts` are host UTC
audit times and must never be used for broker-day risk decisions.

## Database and audit

SQLite WAL with `synchronous=FULL`, enforced foreign keys and a bounded cache persists daily risk, the daily
rollover archive, intents, executed logical trades, close deals, audit rows and the single position
reservation. Every state connection, including restart reconciliation, uses the same hardened factory.
`PRAGMA user_version` is the only schema migration ledger; runtime state APIs check the expected schema and
never alter tables. Migrations are ordered and transactional.

New audit events include `intent_id`, a versioned HMAC-SHA256 signature and the preceding signature hash.
SQLite triggers reject ordinary row updates/deletes. Verification checks signatures and chain order. This
protects against accidental or unsophisticated row tampering; it does not protect against a local owner who
can modify the database, drop triggers, or access the HMAC key. The final chain head is not externally
anchored, so tail deletion cannot be proven offline.

## Trust limits and blockers

Snapshots are caller-supplied; this package cannot authenticate their broker origin, prove atomic
account/position capture, validate broker currency/unit conventions, or recover actual open positions after
a network timeout. Exact broker-side component reconciliation and actual XAU/BTC/ETH metadata are
unverified. Those items, plus Linux RSS for this candidate, remain explicit blockers. No broker adapter,
demo, live or Phase 2.3 activity is authorized.
