# Capital Protection — v0.4.0 invariants and Revision 4.3 trust/cost clarification

**Document revision:** Revision 4.3. Application baseline: v0.4.0; directory name v0.3.0 is historical provenance. The hard-coded v0.4.0 protections remain unchanged. Cost normalization and trusted-input controls are design only; they do not change runtime sizing or prove broker behavior.

The risk engine consumes the frozen `app.config.RISK_LIMITS` policy. Protected module constants and
immutable per-asset staleness values reject ordinary reassignment. These controls protect normal module
callers, not a hostile Python process with access to interpreter memory or the local database/key.

| Invariant | Enforced policy |
|---|---:|
| Per-trade maximum | 0.5% of account equity, including stop distance, current spread, expected adverse slippage, commission, swap and fees |
| Account-wide daily loss lock | 2.0% from persisted broker-day start equity |
| APEX-isolated daily loss lock | 2.0% of persisted APEX start equity, realized net plus broker-reported floating net PnL |
| Concurrent APEX positions | One across supported assets, via SQLite atomic reservation |
| Executed logical trades | Five maximum per broker calendar day |
| Loss streak | Three consecutive completed net losses trigger a 30-minute broker-time pause; breakeven/profit resets streak; streak and cooldown cross day rollover; unresolved net-negative partial closes count toward the breaker |
| Spread guard | Current spread / entry-mid-to-SL-mid distance ≤ 0.20 |
| Future protection | Both SL and TP required, on the broker tick grid, and satisfying directional geometry and broker stop level |
| Execution | `SHADOW_SIM` only; REAL/demo routing absent |

## Daily state

The broker date must be a canonical `YYYY-MM-DD`. Same-day refreshes cannot reset counters or clear locks.
A rollover may skip weekend days only when a trusted broker trading calendar and fresh timestamp evidence prove that no broker date is omitted. A caller-supplied `rollover_authorization` string is not evidence and must not authorize a date change. Every accepted rollover archives the outgoing day verbatim in
`daily_risk_state_history` before the row is replaced. Date rollback and malformed dates reject before any
state mutation. The daily loss lock remains sticky for its broker day and is persisted in SQLite WAL. The
consecutive-loss streak and an unexpired cooldown are retained across a rollover.

## Drawdown denominators

`apex_day_start_equity` may never exceed `account_day_start_equity`, and the account day-start must stay
within a protected 50% band of observed equity at rollover and when read. The APEX allocation cannot change
beyond the same band at rollover. These plausibility checks are not an authority proof: v0.4.0 receives the
values from the caller, so a plausible but false snapshot can still pass. The future gate must derive and
persist denominators from coherent, authenticated account/day-start evidence and reject caller-selected values.

## Position reservation

A successful risk approval claims the unique portfolio slot under `BEGIN IMMEDIATE`, keyed to a hash of the
exact proposal. An unsubmitted claim expires after 30 broker-time seconds. A future dispatcher must mark it
submitted before any network operation; time never frees a submitted/open claim.

A dispatched claim is released only by the v0.4.0 API `release_reservation_after_reconciliation` (or restart
reconciliation with `broker_confirmed_absent_intents`), which requires a non-empty evidence reference, deletes
the claim and writes an audit event in the same transaction. The current code validates only that the string
is non-empty and ≤200 characters. It does not authenticate or bind broker evidence; the reference alone is
not trusted evidence and does not make the release safe. The future verifier must establish account, broker,
intent, order/position/deal identity, source sequence, complete query interval, freshness and anti-replay
properties at point of use. Until then, dispatched claims cannot be safely released; this remains blocked.

## Sizing and quote convention

All proposal prices use a mid-price convention and must align to the broker `tick_size` grid. The loss
distance used for size is `abs(entry_mid - SL_mid) + spread + expected_adverse_slippage`; transaction charges
are added once per lot. This may be conservative, but it prevents spread omission and defines the model
without broker quote semantics. The minimum broker volume is rejected if it exceeds 0.5% equity. Volume is
rounded/validated on a grid anchored at `volume_min`: `volume_min + n * volume_step`.

`confidence` is validated as a value in `[0,1]` but has no authority to alter the fixed risk budget. No
martingale, grid, averaging down or recovery sizing exists.

## Net PnL and components

Signed `DealPnLComponents` must satisfy `net = gross + commission + swap + fees + realized_slippage`, all in
account currency. Costs use their signed PnL effect, normally negative. A net-only deal stores gross and
individual components as NULL (unknown), not fabricated zero. Duplicate deal IDs must match all supplied
values. A closing deal for a logical trade opened on an earlier broker date books on the closing date, and a
close that predates its entry date is refused. Broker authenticity, exact units/signs and partial-fill
semantics still need independent broker-sample review.
