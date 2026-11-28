# APEX-1M — First Product Implementation Readiness and Design Package (Revision 4.3)

**Document:** APEX-PD-001, Revision 4.3 — master audit corrections; trust-bound inputs; corrected ETH cost arithmetic; unresolved host and implementation evidence
**Stage:** A — design and readiness only. No implementation performed, no stage started, no gate open.
**Date:** 2026-11-25
**Application baseline:** v0.4.0 Offline Release Candidate. The directory name contains `v0.3.0` as historical packaging provenance; it is not the application version.
**Supersedes:** Revision 4 (cost normalization, writer ownership, recoverable projections), Revision 3 (final technical clarifications), Revision 2 (independent-review corrections) and Revision 1 (Doc revision 6)
**Scope claim:** Earlier revisions claimed to answer §20 items 1-12 of a First Product Implementation Master Specification; that referenced specification is absent from the supplied tree, so coverage cannot be verified (B-22).
**Companion:** APEX-TA-001 Trust Architecture Proposal, revision 19 — referenced by earlier records but absent from this project tree; its claims are unverified and it is not an approved baseline.

---

## 4. Data-flow diagram

### 4.1 The decision path

**[DESIGN]** One pass, from tick to audit row. The review's finding 2 is addressed at steps 5-7, where verification and use are a single frame rather than two hops.

```
 (1) MT5 terminal
      |  SymbolInfoTick, CopyRates(M1), AccountInfo, positions
      v
 (2) ADAPTER  - polls on schedule; two reads per capture (stability)
      |        - tags each order/position/deal with intent tag where supported
      |        - attests: broker_ts, offset, seq, comment_fidelity, canary
      v
 (3) SEALER   - validates capture -> builds envelope -> Ed25519 sign
      |        - appends to chain, writes to evidence store
      v
 (4) STORE    - evidence_id returned to the core; payload never returned
      |
      v
 (5) GATE FRAME (single function, single connection, no re-entry)
      |  handle = verify_and_bind(evidence_id)
      |     reads bytes itself, by id, from the store
      |     checks: signature, digest, chain, seq, key window, freshness,
      |             capture stability, comment fidelity
      |     mints opaque VerifiedEvidence(handle) with a frame token
      v
 (6) STRATEGY - reads facts FROM THE HANDLE (read-only views)
      |        - indicators -> signal -> proposal (BUY/SELL/WAIT)
      |        - proposal carries strategy id+version, regime, confidence
      v
 (7) RISK GATE- evaluate_risk_proposal(proposal, db_path, handle)
      |        - asserts handle.frame == current frame, digest unchanged
      |        - limits, geometry, sizing, reservation
      |        - a second id, a rebuilt payload or a stale handle -> REFUSE
      v
 (8) SIM      - virtual entry at observed ask (buy) / bid (sell)
      |        - SL/TP lifecycle with gap-through-stop rules (§8)
      |        - excursions, signed P&L components
      v
 (9) LEARN    - queued, bounded writes (§5.5); never inside the gate transaction
      |
      v
 (10) AUDIT   - chained event per decision, rejection, transition, refusal
      |
      v
 (11) API     - read-only projections: positions, P&L, health, research
      |
      v
 (12) DASHBOARD + EXPORTS
```

**[DESIGN]** Steps 5-7 are one uninterruptible unit of work. Nothing between them may perform I/O that could yield the frame, because a yield is an opportunity to swap a handle. The concrete rule set is §4.4.

**[DESIGN] Commit order across the three files.** A capture is committed to `evidence.db` before any decision reads it. The decision then commits its reservation **and its audit row in one transaction in `core.db`**. Learning rows are written afterwards and are replayable from the audit log. No transaction spans two files, so nothing in this design depends on cross-file atomicity (§5.1).

### 4.2 The research path (separate from the decision path)

**[DESIGN]** Research must never share a control path with live decisions; a candidate that stalls or crashes must not stall the engine.

```
 stored market data (immutable, versioned)      trial registry (every attempt)
        |                                              ^
        v                                              |
 candidate generator -> hypothesis + rules + params ---+  (frozen, hashed,
        |                                                  counted for §9.2)
        v
 backtest -> OOS -> walk-forward -> holdout (single use) -> shadow validation
        |                                   |
        |  each stage writes a result row    v
        |                            promotion queue (human only)
        v
 strategy memory (approved | rejected | under research | quarantined)
        |
        v
 Strategy Laboratory view
```

**[DESIGN]** Research reads approved inputs and submits immutable jobs to `apex-learn`; it has no database write role. Only the learning writer commits learning state. Promotion requires recorded human approval.

### 4.3 Failure paths

**[DESIGN]** Every arrow in §4.1 has a defined failure state, and none of them is "carry on":

| Failure | Effect | Visible as |
|---|---|---|
| Adapter cannot reach terminal | no new capture; `EVIDENCE_UNAVAILABLE` | connection status red, last-update age climbing |
| Capture unstable (two reads differ) | retry once after 250 ms, then refuse | data-quality warning |
| Envelope verification fails | decision refused, slot untouched, audit event | reason code on the decision row |
| Handle substituted or stale | `EVIDENCE_SUBSTITUTION_REFUSED`, decision refused | audit event, security counter incremented |
| Fidelity `NONE` on a symbol with two intents | `ATTRIBUTION_AMBIGUOUS`, manual hold | **manual hold** card, not an error toast |
| L2 preconditions unmet | `RECONCILIATION_IMPOSSIBLE`, manual hold | same |
| Broker date unverifiable | `DATE_UNVERIFIED`, entries refused | date banner with the evidence id |
| Learning write fails or exceeds budget | decision stands; memory gap recorded and queued for backfill from audit | system health: learning lag |
| Audit write fails or commit exceeds its budget | decision aborted, no approval, all entries blocked until audit is verified writable | `AUDIT_UNAVAILABLE`, red health, trading halted |
| Cost bound missing, stale or insufficient | entry refused before sizing | `COST_BOUND_UNVERIFIED` on the decision row |
| Cost bound breached by realised costs | entries for that symbol stop, bound invalidated | `COST_BOUND_BREACH`, Risk Monitor red |
| Write lock unavailable within configured measured deadline | decision refused, slot untouched | `RESOURCE_CONTENTION` counter, health amber |
| Backup job fails | risk unaffected; health amber; last good backup age shown | backup card |
| Research write fails | candidate stays at its current state; no promotion path; retry queue | Laboratory: "write pending" |

**[DESIGN]** Learning is mandatory for the product, but a learning-store outage must not become an execution outage or an approval without an audit trail. The decision path degrades to "decide and record the gap"; memory is backfilled from the audit log, which is the authoritative record (§5.9).

### 4.4 The verification boundary, as enforceable rules

**[DESIGN]** This is the correction for review finding 2. Six rules, each requiring a future implementation test; all remain `[REQUIRED — NOT EXECUTED]` until implemented and run.

| Rule | Statement | Enforcement |
|---|---|---|
| **R1 — No payload crosses the boundary** | The only thing a caller may pass about evidence is an `evidence_id`. There is no API that accepts an envelope, a facts object, a dict or a price snapshot | Signature audit of the public surface: no parameter type other than `str` id, `Proposal`, `db_path` |
| **R2 — The gate fetches its own bytes** | The verifier reads the envelope from the store by id inside the gate's frame. It does not accept bytes from the caller, and it does not accept a pre-verified object | Code-level: `verify_and_bind` takes an id and a connection, nothing else |
| **R3 — Verification is at the point of use** | Verification happens in the same frame as the decision that consumes it. A handle minted in another frame, another process or another request is refused | Frame token: process-local, monotonically increasing, compared at use |
| **R4 — The handle is immutable and opaque** | `VerifiedEvidence` is frozen; it exposes read-only projections (equity, positions, quotes, fidelity) and a digest, and no setter, no `__dict__` mutation path and no copy-with-changes constructor | Frozen dataclass with `__setattr__` blocked; equality compares digest |
| **R5 — Strategy code cannot supply facts** | A strategy receives the handle, reads from it, and returns a proposal. The proposal carries no market or account numbers; the gate re-reads them from the handle | Proposal schema has no price/equity/position fields |
| **R6 — Substitution is a security event** | Any attempt to use a stale, foreign or mismatched handle is refused **and** audited, with a counter visible on the dashboard | `EVIDENCE_SUBSTITUTION_REFUSED` audit row, non-zero counter |

**[DESIGN]** The practical effect: the defect where "strategy verified evidence at time T, gate approved at T+n with different facts" is structurally impossible, not merely discouraged. The residual risk is that the verifier itself is wrong, which is what the signature, chain and freshness checks address, and what P-T1 in §12.1 records as accepted risk.

### 4.5 Evidence provenance, account binding, and reconciliation limits (Revision 4.3)

**[DESIGN — NOT IMPLEMENTED OR PROVEN]** An `evidence_id`, non-empty caller reference, local signature, or HMAC proves only that a local component stored/signed bytes; by itself it does not prove broker origin or truth. The gate accepts evidence only through the point-of-use verifier and a configured trust policy. That policy must validate: (1) broker/server identity and environment; (2) account login identifier bound to the protected account configuration; (3) symbol identity and property-capture version; (4) position/deal/order tickets, Magic Number and intent correlation; (5) broker timestamps, server/UTC offset and capture-window bounds; (6) schema, source, signer key ID and key validity; (7) payload digest and append-chain predecessor; (8) monotonic source sequence/high-water state; and (9) nonce/request scope where supported. Duplicate, stale, future, out-of-scope, conflicting, incomplete, substituted, replayed, or unverifiable evidence is rejected and audited. A caller-provided reference is never a credential.

Local Ed25519 attestation identifies the sealer and protects post-capture integrity; it does not make the sealer's upstream observations broker-authentic. There is no broker-signed evidence format or independently anchored trust root in this project tree. Until one is specified and validated against actual XM data, provenance remains an open trust blocker. Restart reconciliation may release a dispatched reservation only when a complete, fresh, account-bound history/position/order capture covers the entire dispatch-to-capture interval, has stable unique identifiers and verified pagination/completeness, and independently establishes absence. If any surface or interval is unavailable, preserve the reservation and block new entries. A non-empty `reconciliation_reference` alone is insufficient.

Account-wide equity and APEX P&L must be read from one verified capture window bound to the same broker, server, account, trade mode and currency. The window must reconcile totals and timestamps across account, positions, and deals; open positions map to APEX only with verified Magic 2002/intent attribution. Magic 1001 and 0 are foreign; any ambiguous netting position, missing deal, unknown commission/swap/fee, currency mismatch, or inconsistent totals makes the APEX-isolated result incomplete and fails closed. The caller cannot supply or select day-start denominators. The denominator is persisted from the accepted broker-day-start evidence record, with a separately reviewed APEX capital-allocation rule; every current snapshot must match its identity and sequence lineage. This design does not authenticate current v0.4.0 function arguments.

---

## 5. Database and learning-memory design

### 5.1 Three mandatory database files

**[DESIGN]** The proposed topology requires three files: `core.db`, `evidence.db`, and `learning.db`. There is no active single-file profile or fallback. SQLite WAL permits one writer at a time per database; a busy timeout limits waiting and does not bound another transaction's duration.

| File | Sole writer | Read-only processes | Contents |
|---|---|---|---|
| `core.db` | `apex-gate` | sealer, learn, research, API/dashboard | reservations, position slot, daily state, locks, accounting, audit chain |
| `evidence.db` | `apex-sealer` | gate, learn, research, API/dashboard | evidence records, evidence chain, key registry |
| `learning.db` | `apex-learn` | gate, sealer, research, API/dashboard | memories A-E, signals, virtual results, trials, holdout access, quality/health projections |

`apex-research` submits immutable jobs to `apex-learn`; it never opens `learning.db` writable. OS identities and file/directory ACLs enforce this split. If the target system cannot enforce designated-writer ownership, the deployment is blocked. SQLite authorizers and advisory locks are supplementary controls only. Backup uses the coordinated snapshot protocol in §5.8.

Cross-file foreign keys are unavailable. Cross-file identity references must be checked at the consuming boundary, replay must be idempotent, and missing projections must be visible as lag. The current v0.4.0 single-database implementation remains unchanged; the three-file design is future architecture, not implemented code.

### 5.2 Memory A-E mapped to tables

| §8 memory | Table(s) | Key fields | Traceability |
|---|---|---|---|
| **A. Market** | `observations`, `candles`, `indicators` | symbol, broker_ts, bid/ask, spread, OHLC, timeframe, indicator set, `evidence_id` | every row names the envelope it came from |
| **B. Signal** | `signals`, `signal_outcomes` | signal id, strategy version, side, regime, confidence, entry/SL/TP, indicator snapshot | outcome in accepted / rejected / missed / invalidated / expired |
| **C. Trade** | `virtual_positions`, `virtual_fills`, `virtual_exits` | position id, lineage to signal, entry/exit prices, fill model, gross and signed components, MFE/MAE, duration, exit reason | net reconciles `gross + components` exactly, or stays NULL |
| **D. Mistake** | `mistakes` | class (false breakout, late entry, wide stop, failed reversal, poor regime, repeat loss), severity, evidence refs | derived, never hand-entered; names the trades that justify it |
| **E. Strategy** | `strategies`, `strategy_versions`, `backtests`, `validations`, `trial_registry`, `holdout_access` | name, version, hypothesis, rules (canonical JSON), params, assets, regimes, dataset refs, metrics, verdicts, trial counts | version is immutable; a change creates a new version |

**[DESIGN]** Four integrity rules make the memory trustworthy rather than merely persistent:
1. **Stored, not recomputed.** `signals` stores the indicator values that produced the decision, so a signal can be reproduced and a mismatch is a defect, not a matter of opinion.
2. **Immutable versions.** `strategy_versions` is insert-only (trigger-enforced, like the audit log). Re-tuning writes a new row.
3. **No orphan learning.** Every learning row carries a reference to an evidence id, a signal id, a decision id or a strategy version. Because those now live in another file (§5.1), the reference is checked at write time and audited nightly by an orphan report; an insight that cannot name an existing sample is not permitted to render (§11.3 of the specification).
4. **No synthetic rows.** Production memory accepts only records derived from sealed captures; test data lives in a separate database file created by the test fixture and is visibly named (D-5).

### 5.3 Retention and volume

**[DESIGN]** At the initial universe — three symbols, M1 candles, one capture per ~5 s — growth is dominated by ticks, not decisions: roughly 1.6 M M1 rows per symbol per year. The design stores:
- candles permanently, per symbol and timeframe;
- ticks for a rolling 30 days, plus every tick touching a decision or an SL/TP event, permanently;
- observations for 30 days, then daily aggregates;
- decisions, trades, mistakes, strategies, trial-registry rows and holdout access permanently, never pruned.

**[ASSUMPTION]** Sizes and rates are capacity-planning estimates, not measurements; Stage B must measure them before they appear in a release note.

### 5.4 Restart and recovery semantics

**[DESIGN]** No restart may clear a lock, a reservation or a pending reconciliation (§14). The mechanism is inherited: `reconcile_on_restart` already refuses to clear a dispatched claim without broker-confirmed absence, and virtual positions are recovered from `virtual_positions` plus the last verified brace of evidence. A virtual position whose exit cannot be proven from stored evidence is marked `RECONCILIATION_IMPOSSIBLE` and held — never closed at an estimated price.

### 5.5 Write budgets and measured latency objectives

**[DESIGN]** These are future measurement requirements, not current performance results or wall-clock guarantees. SQLite progress handlers count virtual-machine operations; they do not bound filesystem I/O, scheduling delay, checkpoint time, or `fsync`. Do not use them as timers.

For each database workload, record decision-path latency separately from background write latency. Measure monotonic-clock elapsed time from request acceptance to durable commit/refusal; report p50, p95, p99, maximum observed, sample size, hardware, OS/kernel, filesystem, SQLite version, database size, WAL state and concurrent load. State timeout and fail-closed behavior. If the gate exceeds its approved latency objective, refuse new entries and raise a health incident. Objectives must be selected after target-host measurement; there is no fixed 20 ms guarantee.

Background work uses bounded batches and may be deferred or retried idempotently. No claim is made that a batch is interrupted at a wall-clock threshold. The gate remains fail-closed on its own configured deadline, with the deadline's clock and scope explicitly tested before implementation. These requirements do not alter current v0.4.0 behavior.

### 5.6 Risk isolation and fail-closed behavior under contention

**[DESIGN]** Isolation is by file first (§5.1) and by transaction discipline second:

| Rule | Implementation |
|---|---|
| One writer for `core.db` | the gate process owns the writable handle; every other module opens the file read-only, and an authorizer denies write verbs outside the gate |
| Decision and audit in one transaction | `BEGIN IMMEDIATE` -> reserve slot -> insert audit row -> `COMMIT`; both or neither |
| Gate deadline | Owner-approved, measured deadline; a timeout is a refusal, never an approval |
| No decision-time write to other files | learning writes are queued and executed after commit; evidence is read-only; research touches neither |
| Readers do not block writers | WAL snapshot reads; the gate holds no read transaction across its own writes |
| Cancellation | a decision exceeding its latency budget aborts and rolls back; nothing partial survives |
| No background job during a decision | backup and checkpoint run outside the decision loop, never as a child of it |

**[DESIGN] Fail-closed under contention.** If `core.db` cannot take the write lock within the configured, measured gate deadline, the decision is **refused** with `RESOURCE_CONTENTION`: the slot is untouched, no approval exists, a counter increments. The engine does not queue the decision, does not extend the timeout and does not proceed optimistically. A refusal costs an opportunity; an approval without a durable record costs the account.

**[DESIGN] What the operator sees.** Risk Monitor shows `refused: contention` rather than a spinner; System Health shows the counter and the timestamp of the last refusal; and the stage gate (§12.5) requires a contention soak with **zero** approvals while `core.db` is deliberately locked by a competing writer.

### 5.7 Research-write failure handling

Research is a read-only job submitter. It sends an immutable, authenticated job request to `apex-learn`; it cannot write strategy memory, validation results, the trial registry, holdout access, or any database. `apex-learn` validates authorization and inputs, commits accepted output in `learning.db`, and returns a durable result identifier. On queue or writer failure, the job remains pending or fails visibly; no candidate state advances and no promotion occurs. Duplicate submissions use a deterministic idempotency key. This is a design requirement, not implemented behavior.

### 5.8 Backup and recovery

**[DESIGN]** The audit chain is the authoritative record, so backup has one non-negotiable property: it must be provable, and a restore must be visible in the audit log.

| Concern | Design |
|---|---|
| Method | SQLite online backup API to a timestamped file, never a file copy of a live WAL database |
| Frequency | every 15 minutes plus once per broker-day rollover (proposed); every backup triggers a rollover backup |
| Verification | each backup is opened and checked: `PRAGMA integrity_check`, `user_version` equals expected, audit chain verifies to the last row, row counts within tolerance of the source |
| Manifest | `backup_manifest.json` beside the file: sha256, size, schema version, first/last audit seq, chain head digest, engine contract version |
| Retention | 48 hourly, 14 daily, 8 weekly, then the rollover set only |
| Destination | separate volume or host; a backup on the same failing disk is not a backup (D-11) |
| Restore | restore into a **new** file, verify chain and schema, then promote with a `RESTORE_EPOCH` audit row naming the backup manifest digest, who restored and why. Reservations active at backup time are recovered as `RECONCILIATION_IMPOSSIBLE` and held |
| Restore drill | one rehearsal per stage, recorded, including a restore from a deliberately corrupted source |
| What a restore cannot fix | anything after the last backup. The gap is stated in the restore record; it is never silently padded |

**[DESIGN]** A backup that has never been restored is a hypothesis. Stage F's gate requires a recorded drill (§12.5).

### 5.9 Audit authority when learning storage is unavailable

**[DESIGN]** When learning storage is unwritable, locked or corrupt:

| Question | Answer |
|---|---|
| Does the risk engine stop? | No. Decisions continue on the audit log and risk tables; they are the protected path |
| Where is the truth? | The chained audit log. Learning memory is a *derived* projection of it, always rebuildable |
| What is lost? | Nothing permanent: the gap is a lag, recorded as `learning_lag_start` in `system_health` |
| How is it recovered? | Backfill job replays audit rows into memory tables, idempotent by `(audit_seq, table)`; the audit log is never pruned, so replay is complete |
| What if the audit log is unavailable? | Then the engine **does** fail closed: no decision without an auditable record. This asymmetry is deliberate — memory can be rebuilt, an unattributable decision cannot be defended |
| What does the dashboard show? | System Health: learning "degraded since HH:MM, N events queued"; Learning Memory: "projection stale, showing records to <seq>" rather than a silently short list |
| What does an export do? | Records the lag window in `LIMITATIONS.txt`; an export taken during a learning outage states which memory tables are incomplete |

**[DESIGN]** That last row is the point of the whole section: a reviewer must never be able to mistake a gap for an absence of activity.

### 5.10 Decision latency and audit durability

**[DESIGN]** No hard 20 ms wall-clock guarantee is specified. A future target-host acceptance run must measure decision request-to-durable-commit/refusal using a monotonic clock and report p50/p95/p99/maximum observed, sample count, host/OS/filesystem/SQLite versions, database size, WAL state and concurrent load. Owner-approved objectives and timeout scope must be fixed before implementation; missing or failed deadline behavior refuses new entries. A progress handler may bound SQLite virtual-machine work only; it does not bound I/O or `fsync`.

Audit and reservation are one transaction. Any lock, disk, I/O, chain, or durable-commit failure means no approval is published, the gate refuses further entries, and recovery requires a write/flush/read-back/chain verification. These are future design requirements, not current v0.4.0 runtime measurements.

## 6. XM Demo read-only adapter design

### 6.1 Boundary of the adapter

**[DESIGN]** The adapter is one package, `app/broker/`, with one public verb: `capture(kind, **window) -> evidence_id`. It has no configuration naming a trade function, and its credential handling is limited to what the terminal already holds — it never receives or stores an account password.

Allowed, exhaustively:

| Purpose | Terminal capability | Kind |
|---|---|---|
| Quotes | `SymbolInfoTick` (bid, ask, last, volume, ms) | tick |
| Completed candles | `CopyRates` with count/shift, close-time honoured | candle |
| History | `CopyRates` over a bounded range | candle |
| Symbols | `SymbolsTotal(false)`, `SymbolInfoString/Integer/Double` | spec |
| Account | `AccountInfoDouble/Integer/String` | account |
| Positions | `PositionsTotal`, `PositionGetTicket/...` | positions |
| Orders and history | `OrdersTotal`, `HistoryDealsTotal` in a window | deals |
| Session data | symbol session quotes where the broker exposes them | calendar |
| Server time | `TimeTradeServer`, `TimeGMT`, `TimeCurrent` | clock |

**[DESIGN]** Forbidden, enforced by a static check rather than convention (§12.3): `OrderSend`, `OrderSendAsync`, `OrderModify`, `OrderClose`, `OrderCloseBy`, `OrderDelete`, pending placement of any kind, `WebRequest`, `SendMail`, `SendFTP`, and any EA, script or service launched on the terminal's trade context.

### 6.2 Capability probe — before any data, a refusal test

**[ASSUMPTION]** Broker and terminal behaviour is unknown until probed. **[DESIGN]** The probe must *prove* each capability and report a matrix rather than assume one:

| Probe | Passes only if | If it fails |
|---|---|---|
| Terminal reachable, logged in, demo | account number and `trade_mode` returned; `ACCOUNT_TRADE_MODE_DEMO` | Stage B stops; no capture |
| Symbol discovery | exact symbol resolves for the requested base, no suffix guess | symbol recorded unavailable, never substituted |
| Two-read stability | identical bids/asks across 250 ms | capture refused as unstable, retried once |
| Comment fidelity | a probe object round-trips its comment intact | fidelity downgraded to L2 or NONE, recorded per capture |
| Commission visibility | `position.commission` present, or an account-level schedule exists | recorded Unknown, never 0 |
| Swap visibility | swap fields present and non-sentinel, or a schedule exists | recorded Unknown, never 0 |
| Deal history depth | requested lookback fully returned, with a continuation or truncation signal | lookback shortened to the proven depth and stated |
| Server time | `TimeTradeServer` and `TimeGMT` both available and consistent within a second | date model degrades to lower-bound-only and says so |
| Session data | weekly sessions retrievable for each symbol | calendar evidence unavailable; rollover falls back to the boundary rule |
| Account mode | hedging vs netting identified | ambiguous netting forces `ATTRIBUTION_AMBIGUOUS` on multi-intent positions |

**[DESIGN]** The matrix is written to `data_quality_events` at every start and rendered verbatim in System Health. This is how "if a required broker capability is unavailable, document the exact limitation" (§19) becomes a data artefact rather than a footnote.

### 6.3 Symbol discovery, not symbol guessing

**[DESIGN]** No literal `"XAUUSD"` appears in the adapter. Discovery is: enumerate all symbols (not only Market Watch); read `SYMBOL_DESCRIPTION`, `SYMBOL_CURRENCY_BASE/PROFIT/MARGIN`, `SYMBOL_TRADE_CONTRACT_SIZE`, `SYMBOL_TRADE_TICK_SIZE/VALUE`, `SYMBOL_VOLUME_MIN/STEP/MAX`, `SYMBOL_TRADE_STOPS_LEVEL`, `SYMBOL_TRADE_MODE`; match candidates to an asset by base-currency and description rules, recording every candidate and the reason for the pick; refuse when two candidates are equally plausible; persist the selection with its envelope id so it is auditable and revisitable when the broker renames suffixes.

**[ASSUMPTION]** XM's demo server may expose gold as `XAUUSD`, `XAUUSD.`, `XAUUSDm` or otherwise, and may or may not carry BTC/ETH on the account's instrument set. The design handles every outcome; it does not predict which occurs. A symbol the broker does not list is reported unsupported, never simulated.

### 6.4 Capture semantics

**[DESIGN]** A capture is a *window*, not a snapshot, because the broker has no transaction across calls: `request_broker_ts` before the first read and `response_broker_ts` after the last; a second read of the same surfaces 250 ms later, compared by digest; totals cross-checked against list length (`positions_total == len(positions)`); the server/UTC offset recorded for the date model; the whole window sealed as one envelope, so a partially-read state cannot be mistaken for a coherent one. Incoherence is a first-class outcome: a capture that fails any check is refused, not averaged, and the decision that wanted it is refused too.

### 6.5 Freshness and degradation

| Data | Fresh limit (inherited) | Degraded behaviour |
|---|---|---|
| XAU tick | 20 s | no new decisions on XAU |
| BTC/ETH tick | 15 s | no new decisions on that symbol |
| Completed M1 bar | 90 s | regime classification withheld |

**Per-source freshness contract (Revision 4.3).** A future capture must carry distinct broker timestamp, receive timestamp and maximum age for each `(symbol, surface)` tuple: tick, completed bar, symbol properties, account, positions and deal history. Account and position snapshots have their own policies and are not assigned the current proposal symbol's tick threshold. Validate each before deriving a coherent combined view; one fresh surface cannot refresh another. Missing timestamps, stale or future values, mixed account identity, or incompatible capture windows refuse the decision. The existing v0.4.0 API supplies one shared `account_snapshot_ts` and `position_snapshot_ts` for the proposal and uses the proposal base's threshold for those surfaces; independent per-symbol/type freshness is not established.
| Account snapshot | capture window | entries refused if older than the window |
| Positions | capture window | reconciliation held, not guessed |

**[VERIFIED]** The first three limits already exist as protected constants in `app/config.py` and are enforced by the current gate; the adapter does not redefine them.

### 6.6 What the adapter deliberately cannot do

**[DESIGN]** It cannot report a fill it did not observe, infer a commission it was not given, reconstruct a missed tick, or prove its own host is uncompromised. Those limits are restated in the report package's limitations file rather than smoothed over in the UI.

### 6.7 Exposed field versus verified semantics

**[DESIGN]** Review finding 4. An API that returns a field is not a broker that guarantees its meaning. The adapter therefore records, per field, whether the field was merely **exposed** or its **semantics verified**, and the difference propagates into every decision and export.

| Field | Exposed by | Semantics verified by | If unverified, the product does |
|---|---|---|---|
| bid / ask | `SymbolInfoTick` | two-read stability, spread sign, monotonic tick time, cross-check against `SymbolInfoDouble(SYMBOL_BID/ASK)` | refuses captures that fail stability; never uses a single read |
| spread | derived ask-bid | compare with `SYMBOL_SPREAD` in points and with the guard constant | uses the derived value, records both, refuses when they disagree beyond one point |
| contract size, tick value, volume step | `SymbolInfoDouble/Integer` | unit test against a known-instrument sanity range and a stated consistency identity (tick value x tick size relation), recorded as a probe result | refuses to size a position: no sizing without verified economics |
| commission | `position.commission`, deal `commission` | a controlled round-trip cannot be performed read-only, so semantics are **verified only if the broker reports a non-zero value on a historical deal of known type**; otherwise Unknown | stores NULL, sizes with the conservative estimate, and marks the trade's net `component unknown` |
| swap | `position.swap`, deal `swap` | overnight boundary observation on a known position, or a published schedule captured as evidence | stores NULL where unknown; accrual never invented |
| deal history | `HistoryDealsTotal` / `HistoryDealGetTicket` | completeness test: request N days, assert count equals the server's reported total for the window and that a sentinel deal from a later window is absent | shortens the lookback to the proven depth, records the truncation |
| order/position comment | `position.comment`, deal `comment` | round-trip probe with a distinctive tag; measure truncation length and character set | downgrades fidelity to L2/NONE and reduces what absence is allowed to prove |
| server time | `TimeTradeServer`, `TimeGMT` | offset measured repeatedly over a session; drift beyond a bound is a failure | date model degrades to lower-bound-only, entries refused where the date is an input |
| session calendar | `SYMBOL_SESSION_*` / weekly sessions | compare declared sessions against observed tick gaps for a week | rollover falls back to the boundary rule; the gap is recorded |
| account mode | `ACCOUNT_MARGIN_MODE` | multi-intent probe is not possible read-only; inferred from position structure | netting or unknown forces `ATTRIBUTION_AMBIGUOUS` on multi-intent positions |

**[DESIGN]** The rule that follows: **no verified semantics, no dependent capability.** Sizing without verified contract economics is refused; net P&L without known components is NULL; attribution without verified comment fidelity is `ATTRIBUTION_AMBIGUOUS`. Each refusal is a designed outcome, not an error.

### 6.8 Adapter verification tests (review finding 4)

**[DESIGN]** Six verification groups. They require future authorized read-only probe evidence and reduced offline regression coverage; none has been executed in this offline assignment.

| Group | What is asserted | Test |
|---|---|---|
| Account and position snapshot consistency | `positions_total` equals the list length; each position's symbol resolves; a changing position between reads makes the capture incoherent | Future probe evidence required; [REQUIRED — NOT EXECUTED] |
| Commission and swap semantics | known-value deal reconciles commission; absence yields NULL not 0; swap accrues on evidenced rollover; schedule is reconciled against observed accrual | COST-09 through COST-11 plus broker evidence; [REQUIRED — NOT EXECUTED] |
| Historical deal completeness | requested window is complete; truncation is detected and recorded; duplicate deal IDs are rejected; out-of-window deals excluded | Future probe evidence required; [REQUIRED — NOT EXECUTED] |
| Comment fidelity | probe tag round-trips; truncation is measured; decisions relying on absence refuse below verified fidelity | Future probe evidence required; [REQUIRED — NOT EXECUTED] |
| Server time and session calendar | offset stable; declared sessions match observed gaps; session boundary crossing marks capture incoherent | Future probe evidence required; [REQUIRED — NOT EXECUTED] |
| Missing or stale data | each freshness limit enforced; missing/stale fields refuse rather than default; stale capture cannot approve | COST-13/COST-14 plus broker evidence; [REQUIRED — NOT EXECUTED] |

### 6.9 What remains unverified until G2 opens

**[ASSUMPTION]** Nothing in §6.7 is verified today, because no terminal is available. The column "semantics verified by" describes the probe that will decide the question, not a result. Until the probe runs, every economics-dependent path stays refused by design, and the capability matrix reads `not proven`.

### 6.10 Cost normalization, uncertainty, and fail-closed sizing

**[DESIGN]** This is a proposed model, not implemented in v0.4.0. No broker contract, account currency, or XM instrument specification is assumed. All prices, metadata and currencies below are illustrative fixtures only. All final risk amounts are in account currency `A`.

#### 6.10.1 Canonical units and price risk

| Quantity | Symbol | Unit |
|---|---|---|
| Entry price | `P_entry` | instrument price units |
| Stop price | `P_SL` | instrument price units |
| Distance | `D_price = abs(P_entry-P_SL)` | instrument price units |
| Volume | `V` | broker-defined volume units |
| Contract multiplier | `C` | broker metadata units per volume unit |
| Tick size | `T` | instrument price units per tick |
| Tick value | `TV` | account currency per tick per one volume unit; must state whether volume is already included |
| Quote currency | `Q` | broker symbol metadata |
| Account currency | `A` | account metadata |
| FX rate | `FX_QA` | account currency per one quote currency, with side and timestamp |
| Commission, swap, fees | `Comm_A`, `Swap_A`, `Fees_A` | account currency |
| Slippage | `Slip_price` or `Slip_A` | instrument price units or account currency; representation is tagged |

**Executable-price convention.** A buy opens at ask and closes/sells at bid; a sell opens at bid and closes/buys at ask. Stop execution uses the applicable closing side. The entry and exit executable prices already include the quoted spread. Do not add the same observed spread again. A separately estimated spread-widening allowance may cover only widening beyond the spread already represented by the executable-price scenario.

**Method A — tick value (primary when verified).** `N_ticks = D_price / T`; `PriceRisk_A = N_ticks × TV × V`, only when `TV` is account-currency value per tick per one volume unit. If broker tick value already includes volume, omit the extra `V`. Where loss and profit tick values differ, use the conservative loss-side value applicable to the direction. Reject non-integral tick geometry when the instrument requires tick-aligned prices.

**Method B — contract value (only with verified contract semantics).** `PriceRisk_Q = D_price × C × V`; `PriceRisk_A = PriceRisk_Q × FX_QA`. Use only when the broker contract multiplier and quote-currency relationship support these units. Do not combine Method A and B in one calculation. If both are supplied, independently compute both and refuse when the difference exceeds a documented, instrument-specific tolerance.

**Dimensional cross-check.** When `C` has units underlying units per broker-volume unit and `T` is quote-currency price per underlying unit per tick, the expected tick value is `TV = T × C` in quote currency per tick per volume unit. Thus `(D_price/T [ticks]) × TV [Q/tick/unit] × V [unit]` and `D_price [Q/underlying] × C [underlying/unit] × V [unit]` both yield quote currency. Convert the resulting amount to account currency once. Do not use this identity for broker metadata that defines tick value in another currency or already embeds volume; reconcile those semantics explicitly first.

All broker metadata is instrument/account driven. Missing, stale, ambiguous, non-finite, or dimensionally inconsistent data means refusal before sizing. FX conversion records source, bid/ask side selected for the cash-flow direction, timestamp, freshness limit, and rounding rule. Convert only once. Round risk upward to the account currency’s minor unit; never round down to create budget headroom.

#### 6.10.2 Non-price cost functions and inclusion rules

Each function returns a signed or conservatively absolute amount in `A`, and exposes its inputs and units:

| Component | Normalization rule |
|---|---|
| Commission | Apply broker schedule to volume/notional using its exact unit and scope. Record per-side versus round-turn. For a per-side rate, include entry and expected exit sides exactly once. |
| Swap | Apply broker schedule by side, volume, eligible rollover dates and holding horizon. Apply triple-swap only on the documented broker rollover. Unknown schedule/accrual refuses overnight exposure. |
| Fees | Include each separately charged fee once. Signed rebates may reduce observed cost only when contractually evidenced; otherwise size using non-negative cost and record uncertainty. |
| Slippage | If expressed as price, translate through the selected price-risk method. If already monetary, convert currency once. Exclude execution-price slippage already present in the scenario. |
| FX conversion | Convert each foreign-currency amount once using the conservative executable conversion side and a fresh quote. Include a separate conversion fee only if charged separately. |
| Spread | Embedded in executable entry/exit prices. Add only a distinct, evidenced adverse-widening reserve not already represented in those prices. |

`NonPriceCost_A = Comm_A + Swap_A + Fees_A + AdditionalSlippage_A + FXCost_A`.
`PlannedRisk_A = PriceRisk_A + NonPriceCost_A + StressReserve_A`.
`RiskBudget_A = current_equity_A × 0.005`.
An entry is refused unless `PlannedRisk_A <= RiskBudget_A`, including minimum-volume checks. This is a pre-trade design budget, not a guarantee against gaps, discontinuities, or unbounded adverse execution. Actual costs are reconciled after each simulated outcome; any overrun triggers the incident policy in §6.10.4.

| Component | Embedded in executable prices? | Separately added? |
|---|---|---|
| Quoted spread | Yes, at entry/exit sides | No; only incremental widening not already represented |
| Slippage | If actual executable prices include it | Only unrepresented reserve |
| Commission | No, unless broker evidence proves inclusion | Yes, once |
| Swap | No | Yes, once |
| Fees | Only when evidenced as embedded | Otherwise yes, once |
| FX conversion | Depends on conversion method | One method, once |

#### 6.10.3 Reproducible illustrative examples

The following values are invented test fixtures, not broker specifications. Each assumes USD account currency and USD quote currency (`FX_USD,USD = 1`), except Example C, which explicitly converts EUR quote amounts to USD. Commission is a **round-turn** percentage of notional unless stated. The instrument executable prices already include observed spread. Statistical widening and slippage figures below mean incremental costs beyond those prices. There is no independent statistical multiplier. **Runtime limit:** v0.4.0 `validate_symbol_properties` requires profit currency to equal account currency, so it does not accept Example C's EUR-profit/USD-account combination; cross-currency conversion is a design fixture only. Runtime sizing also uses the larger of contract-path and tick-path results but does not reject a mismatch; blocker B-23 requires a future unit/tolerance check and refusal.

**Example A — XAUUSD fixture.** Observed quoted spread is `0.18 USD/oz`, already embedded in ask/bid executable prices and added separately as `$0.00`; only the distinct `0.02 USD/oz` widening reserve below is added. `V=0.02 lot`, `C=100 oz/lot`, `T=0.01 USD/oz`, verified `TV=1 USD/tick/lot`, `P_entry=2000.00`, `P_SL=1997.00`, round-turn commission `$0.50/lot`, swap reserve `$0.00`, fees `$0.00`, incremental widening `0.02 USD/oz`, slippage reserve `0.03 USD/oz`. Price risk: `abs(2000-1997)/0.01 × $1 × 0.02 = $6.00`. Commission: `$0.50/lot × 0.02 lot = $0.01`. Widening: `0.02 USD/oz × 100 oz/lot × 0.02 lot = $0.04`. Slippage: `0.03 × 100 × 0.02 = $0.06`. Total: `$6.00+$0.01+$0+$0.04+$0.06 = $6.11`. At `$10,000` equity, budget is `$50.00`; this fixture passes the pre-trade budget check.

**Example B — BTC fixture.** Observed quoted spread is `$0.80/BTC`, already embedded in executable prices and added separately as `$0.00`; `$0.10/BTC` below is incremental widening. Broker volume is defined by this hypothetical metadata as `0.01 BTC` per volume unit; choose `V=1 unit`, `C=0.01 BTC/unit`, tick `0.01 USD/BTC`, and verified `TV=$0.0001/tick/unit`. `P_entry=61,240`, `P_SL=61,040`, distance `$200/BTC`; `N_ticks=20,000`; price risk `20,000 × $0.0001 × 1 = $2.00`. Round-turn commission is `0.02% × 0.01 BTC × $61,240/BTC = $0.12248`. This explicitly resolves the one-side arithmetic; a separately charged second side would be added only if the fixture schedule said the quoted rate is per-side. For the hypothetical swap unit `0.0003 BTC per BTC position per bar`, eight bars cost `0.0003 × 0.01 BTC × 8 = 0.000024 BTC`; at the fixture conversion price `$61,240/BTC`, swap is `$1.46976`. Fees are `$0.00`; incremental widening is `$0.10/BTC × 0.01 BTC = $0.001`; slippage is `$0.20/BTC × 0.01 BTC = $0.002`. Total before rounding: `$2 + $0.12248 + $1.46976 + $0 + $0.001 + $0.002 = $3.59524`; rounded upward to cents: `$3.60`. Budget `$50.00`; fixture passes. This recalculates the earlier 8-bar swap form from first principles; `$14.70` does not follow from the stated fixture inputs.

**Example C — ETH fixture with non-USD quote.** Observed quoted spread is `0.34 EUR/ETH`, already embedded in executable entry/exit prices and added separately as `$0.00`. The distinct `0.34 EUR/ETH` widening value below is an incremental stress fixture beyond that observed spread. Define `V=0.10 unit`, `C=1 ETH/unit`, `T=0.01 EUR/ETH/tick`, and `FX_EUR,USD=1.08 USD/EUR`. Dimensional consistency requires `TV=T×C=0.01 EUR/tick/unit`; the previously stated `0.001 EUR/tick/unit` was 10× too small and is withdrawn. With `P_entry=3,010 EUR/ETH` and `P_SL=3,000 EUR/ETH`, `D_price=10 EUR/ETH` and `N_ticks=10 EUR/ETH ÷ 0.01 EUR/ETH/tick = 1,000 ticks`. Contract path: `10 EUR/ETH × 1 ETH/unit × 0.10 unit = 1.00 EUR`; tick path: `1,000 ticks × 0.01 EUR/tick/unit × 0.10 unit = 1.00 EUR`. Convert once: `1.00 EUR × 1.08 USD/EUR = $1.08`. Round-turn commission `$0.45`, swap `$0.36`, and fees `$0.05` are directly USD-denominated fixture amounts. Incremental widening: `0.34 EUR/ETH × 1 ETH/unit × 0.10 unit = 0.034 EUR`; convert: `0.034 EUR × 1.08 USD/EUR = $0.03672`. Slippage: `0.45 EUR/ETH × 1 ETH/unit × 0.10 unit = 0.045 EUR`; convert: `0.045 EUR × 1.08 USD/EUR = $0.04860`. Total: `$1.08+$0.45+$0.36+$0.05+$0.03672+$0.04860 = $2.02532`; round upward to cents: **$2.03**. At `$10,000` equity, the illustrative 0.5% budget is `$50.00`; the hypothetical fixture passes. The erroneous `$1.05332/$1.06` result is not current.

#### 6.10.4 Evidence and statistical allowance

Contractual evidence requires an authoritative source, instrument/account scope, units/currency, effective and expiry/review dates, evidence identifier and hash, and reproducible verification. Statistical evidence requires a defined observation sample, period, regime scope, quantile convention, dependence treatment, outlier policy, freshness, and model expiry.

**[DESIGN] Statistical estimator:** use an empirical order statistic of non-overlapping, independently defined adverse-cost episodes, with the exact quantile convention and raw sample provenance stored. Report sample count, data window, quantile estimate, and a distribution-free binomial confidence interval for the exceedance probability. Do not multiply an already estimated q99 by `2.58`; that multiplier is not a general tolerance-bound conversion. If sample count cannot support the required quantile/uncertainty statement, if observations are dependent or regime-mixed without adjustment, or if evidence is stale, mark `RISK_ALLOWANCE_UNSUPPORTED` and refuse. Empirical quantiles do not guarantee future coverage; tails, regime shifts and gaps remain possible.

#### 6.10.5 One authoritative actual-cost breach policy

| Condition | Required action |
|---|---|
| Actual cost at or below the supported allowance | Continue shadow observation; reconcile the actual amount |
| Actual cost above any statistical allowance (including between 1× and 2×) | Immediately suspend new entries for that symbol; record incident, reconcile simulated result, investigate and refresh evidence |
| Actual cost above 2× a statistical allowance | Same immediate suspension plus critical incident and invalidation of that statistical model |
| Contractual bound exceeded | Immediate symbol halt and investigation |
| Missing, stale, expired, or inconsistent evidence/calculation | Reject new entry; do not treat unknown as zero |
| Planned risk cannot be shown within the 0.5% budget | Reject entry |

The 2× threshold escalates severity only; it does not defer the suspension already required above 1×. No rolling percentage of trades excuses a single breach. Existing shadow positions are not silently erased: finish the documented simulation, book actual costs once, mark the symbol suspended, and preserve the event. Resumption requires incident closure, fresh evidence and bound ID, reproducible recalculation, and recorded human approval. These rules are design requirements, not implemented behavior.

#### 6.10.6 Cost test specifications

Future cost tests are listed in `FUTURE_ARCHITECTURE_TEST_MATRIX.md`; all are `[REQUIRED — NOT EXECUTED]`. They cover BTC commission, ETH conversion, gold tick value, dual-method consistency, single application of volume/FX, spread/slippage inclusion, commission scope, swap sign/unit/triple rollover, rebates, missing/stale/wrong-currency metadata, minimum-volume refusal, equality at 0.5%, and exceedance refusal.


---

## 7. Strategy lifecycle design

### 7.1 States

**[DESIGN]** Seven states, matching §10 of the specification, with one addition the specification implies but does not name: `QUARANTINED`, for a live strategy whose evidence or performance has invalidated its approval.

```
  RESEARCH --> BACKTEST --> OUT_OF_SAMPLE --> WALK_FORWARD --> HOLDOUT
      |            |              |                |             |
      | fail       | fail         | fail           | fail        | fail
      v            v              v                v             v
  REJECTED <-------+--------------+----------------+-------------+
      ^
      |                                          +------------+
      +------------------------------------------| SHADOW     |
                                                 | VALIDATION |
                                                 +-----+------+
                                                       | pass
                                                 +-----v------+
                                                 |   HUMAN    |  (only a person moves this)
                                                 |  APPROVAL  |
                                                 +-----+------+
                                                       | approved
                                                 +-----v------+
                                                 |  APPROVED  |--> QUARANTINED
                                                 +------------+   (evidence or performance
                                                                   regression)
```

**[DESIGN]** A failed candidate is never deleted and never silently retried under the same version: it returns to `REJECTED` with its reason, and any change produces a new version (§7.3). Only `HUMAN_APPROVAL` requires a person, and nothing promotes to trading — `APPROVED` means "eligible to be selected by the shadow engine", not "deployed".

### 7.2 Gates and what each must prove

| Gate | Proves | Refuses when |
|---|---|---|
| Backtest | the rule set executes without look-ahead over the training window | any bar index uses data at or after its own close |
| Out-of-sample | the edge survives unseen data | OOS expectancy <= 0 or sample below threshold |
| Walk-forward | the edge survives re-optimisation | median fold negative, or parameter drift unbounded |
| Holdout | the edge survives data no one has tuned against (§9.3) | holdout already used for this candidate family, or sample below threshold |
| Shadow validation | the strategy behaves the same on **live** XM data as in backtest | live signal rate, win rate or drawdown deviates beyond tolerance |
| Human approval | judgement, not arithmetic | no named approver, no date, no version hash |
| Quarantine | a live strategy has stopped matching its approval | rolling drawdown beyond the approved envelope |

### 7.3 Versioning and reproducibility

**[DESIGN]** A strategy version is a frozen tuple:

```
version_hash = sha256(
    canonical_json(rules)      # entry/exit/SL/TP logic, as an expression tree
  || canonical_json(params)    # every tuned value, including defaults
  || indicator_set_hash        # indicator definitions and parameters
  || dataset_id                # immutable dataset reference (symbols, range, timeframes)
  || engine_contract_version   # semantic version of evaluation semantics
  || fill_model_version        # §8, because fill assumptions change every result
)
```

Rules that follow:

1. Any change to rules, parameters, indicator definitions, dataset or fill model produces a **new** `version_hash`; editing a stored version is a schema-level impossibility (insert-only trigger).
2. A backtest names the exact hash, dataset and engine contract, so two people can rerun it and compare digests, not prose.
3. An ML component may propose a new version, never mutate one. Its proposal enters at `RESEARCH` with the same gates, and its hypothesis must be stated in words (§9.1 of the specification).
4. Live decisions record the hash they used, so a regression is attributable to a version rather than to "the system".

**[DESIGN]** `engine_contract_version` and `fill_model_version` are included because a change to indicator semantics or fill assumptions silently changes every result; without them, two identical hashes could produce different numbers and the reproducibility claim would be false.

### 7.4 Anti-look-ahead and leakage controls

| Control | Mechanism |
|---|---|
| No future bars | the evaluator receives a cursor; bars at or after it are unreadable (assertion, not convention) |
| Point-in-time indicators | computed per bar close, cached by `(symbol, timeframe, bar_ts, indicator_hash)` |
| Chronological splits | split by timestamp, never random; the boundary is stored with the dataset |
| Embargo | a gap of at least the longest holding period, so a trade cannot span the boundary |
| Regime labels | labelled from data available at label time only; a revision creates a new dataset id |
| Survivorship | all discovered symbols retained, including ones later dropped from the universe |
| Holdout isolation | holdout rows are unreadable by the tuning process; access is a logged, single-use event (§9.3) |

---

## 8. Virtual execution realism

**[DESIGN]** Review finding 5. Revision 1 said "virtual entry at observed bid/ask" and "SL/TP lifecycle" without saying what happens when price jumps past a level. That omission would have produced optimistic journals, and optimistically wrong learning. This section fixes the fill model. It applies to `SHADOW_SIM` only; nothing here implies an order route.

### 8.1 Price basis

| Event | Price used | Never |
|---|---|---|
| Buy entry | observed ask at the capturing tick | mid-price, or a price between bid and ask |
| Sell entry | observed bid at the capturing tick | mid-price |
| Long exit (SL or TP) | observed bid | ask, or the SL/TP level by default |
| Short exit (SL or TP) | observed ask | bid |
| Spread | the captured spread for that tick, floored at the guard constant | a fixed nominal spread |
| Slippage | modelled deviation applied to stop exits (§8.2), recorded per trade | zero by assumption |

### 8.2 Gap-through-stop behaviour

**[DESIGN]** A stop is a trigger, not a price guarantee. The fill model:

| Situation | Fill price | Flag recorded |
|---|---|---|
| Price trades through the stop within the tick stream, no gap | stop level (plus modelled slippage) | `normal_stop` |
| First observed price after the stop is beyond it (gap) | **that observed price** — worse for the position | `gap_through_stop` |
| Gap larger than a configured multiple of ATR | observed price, and the trade is flagged for review | `gap_through_stop_extreme` |
| No observation for longer than the no-tick threshold | position stays open and marked; exit price is the first observed price on return | `no_tick_gap` |
| Disconnection across the stop | same as no-tick; never a synthesised fill | `reconnect_gap` |

**[DESIGN]** The rule in one sentence: for a stop, the fill is the **first executable observed price at or beyond the stop**, never the stop itself when the market skipped it.

### 8.3 Take-profit behaviour and favourable gaps

| Situation | Fill price | Flag |
|---|---|---|
| Price trades at or through TP | TP level | `normal_tp` |
| Price gaps beyond TP (favourable) | TP level — the credit is **not** taken beyond the level | `favourable_gap` |
| TP level inside the spread at the moment of trigger | TP level only if the bid/ask actually reached it; otherwise no fill | `no_fill` |

**[DESIGN]** Favourable gaps are deliberately not credited in full. A limit order may fill at the level or better, but assuming the better price on every gap is an unearned edge, and it would bias every validation statistic upward. The conservative choice is recorded, not hidden.

### 8.4 Sparse observations and both-levels ambiguity

**[DESIGN]** Review finding 3. Two captures are samples, not a path, and timestamps on them do not establish what happened in between. The simulator may only claim a path when it has a verified contiguous tick sequence.

| Situation | What the simulator may assume |
|---|---|
| Verified contiguous ticks cover the interval (monotonic timestamps, no gap beyond the threshold, all sealed) | the path is known to tick resolution; the first level crossed fills, exit flagged `TICK_RESOLVED` |
| Only bracketing captures, or the tick sequence has a gap, and both SL and TP lie inside the observed range | the path is **unknown**; the **stop is assumed first**; `AMBIGUITY_STOP_FIRST` and `DATA_GAP` recorded with the gap duration and both capture ids |
| One level inside the observed range, the other outside | that level fills; no ambiguity flag, but the gap is still recorded |
| No capture for longer than the no-tick threshold | position stays open and marked; exit is the first observed price on return, flagged `NO_TICK_GAP` |
| A single candle covers both levels and no ticks exist | stop first, `INTRABAR_AMBIGUITY` plus `DATA_GAP` |

**[DESIGN]** The ambiguity is neither an error nor a silent assumption: it is a recorded property of the exit. Four consequences follow:
1. The journal and every export carry the flags, so a reader can count how many exits were decided under uncertainty.
2. Validation reports the ambiguous fraction and runs a **worst-case variant** in which every ambiguous exit is treated as a loss (§9.5). A candidate that passes only without that variant does not pass.
3. Learning excludes ambiguity-flagged trades from mistake classification by default, because a mis-classified ambiguous exit teaches the wrong lesson.
4. The dashboard shows the count, not a percentage that implies resolution.

**[DESIGN]** The rule in one sentence: the simulator measures what the evidence supports and records the rest as uncertainty; it never reconstructs a price path from two endpoints. `fill_model_version` covers these rules, so changing them changes every affected `version_hash`.

### 8.5 Costs and P&L composition

**[DESIGN]** `net = gross + commission + swap + fees + slippage`. Each component is three-valued: known, unknown, or not applicable. Unknown stays NULL — never 0 — and a trade with an unknown component shows `net (component unknown)` in the journal and in exports, with the known subtotal labelled as such.

**[DESIGN]** For **entries**, sizing uses the documented contractual charges plus supported incremental statistical/stress reserves to compute `planned_cost_reserve_A`; a statistical allowance is not a maximum. An entry whose evidence or calculation cannot be supported is refused. For an **open position**, a component that later proves unknown stays NULL and the trade is flagged `COST_UNCONFIRMED`; nothing is back-filled with a guess.

### 8.6 What every virtual exit must record

| Field | Why |
|---|---|
| `fill_model_version` | results are only comparable within one model |
| `trigger_price`, `fill_price`, `deviation` | makes the gap visible in the journal and in exports |
| `flags` (gap, extreme, no-tick, ambiguity, favourable) | lets analysis exclude or stratify them |
| `evidence_id` of the exit capture | the exit is attributable, not asserted |
| `components` with NULLs where unknown | prevents a fabricated net |
| `cost_bound_id`, `planned_cost_reserve_A` | the approval is tied to the evidence and reserve used in sizing; the statistical part is not a maximum |
| `ambiguity_flags`, `gap_duration_ms` | the exit states its own uncertainty |

### 8.7 What is still not modelled, and is stated as such

**[DESIGN]** Queue position, partial fills, requotes, broker-side stop hunting, liquidity holes inside a single tick, and execution latency are outside the model. The journal never claims to be a broker fill. Virtual results are neither a proven upper nor lower bound on executable profitability; they are model outputs with explicit unobserved execution dimensions. The review package's `LIMITATIONS.txt` lists these gaps. Stage E must retain conservative ambiguity flags rather than average them away.

**[DESIGN]** The worst-case variant of §8.4 is the discipline that keeps this honest: a strategy is accepted only if it survives both the flagged-fill treatment and the treatment in which every ambiguous exit is a loss. Reporting the optimistic number alone is how a simulator becomes a marketing document.
