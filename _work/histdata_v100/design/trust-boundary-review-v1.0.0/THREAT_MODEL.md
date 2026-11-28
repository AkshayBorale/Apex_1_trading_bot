# Trust Boundary Threat Model — v1.0.0

## Assets and safety properties

1. Capital-protection decision inputs: account/server identity, account mode/currency, equity, start-of-day denominators, positions, orders, deals, prices, contract metadata, costs, timestamps and calendars.
2. Reservation state: a dispatched intent must not be freed while an order/fill/position may exist.
3. Monotonic daily lock/date/high-water state; audit and evidence records; local HMAC key; account credentials and personal/account identifiers.
4. Required properties: correct account binding; freshness; completeness; consistent capture window; replay resistance; exactly-once accounting; durable lock state; auditable fail-closed decisions.

## Actors and trust zones

| Actor/zone | Baseline trust |
|---|---|
| Python caller using `evaluate_risk_proposal` | Untrusted for all broker facts. May provide valid-looking but false data. |
| APEX process and SQLite owner | Local trusted computing base only if deployment policy establishes it; current repository does not establish isolation. A process/database owner can alter ordinary caller inputs and potentially local records/key. |
| Future local collector | A proposed trust boundary. May be trusted as the source of local observations only if its binary/config, OS identity, IPC, host and recovery state are controlled. Not a broker trust root. |
| MT5 terminal and broker feed | External data source; the current project has not inspected or authenticated either. Terminal output may be stale, incomplete, switched to another account, or affected by host compromise. |
| Host administrator/kernel/storage | Highly privileged. Can generally bypass local ACLs, alter process/files, restore old snapshots, or access memory/key. Must be treated as a residual trust assumption absent hardware/remote anchoring. |
| Independent reviewer/project owner | Human governance, not a runtime cryptographic control. Must approve trust policy and future integration separately. |

## Adversaries and failure scenarios

- Caller fabricates plausible equity, floating P&L, positions, account identity, date, timestamps, symbol properties or costs.
- Caller fabricates a nonempty reconciliation reference or declares an intent absent while a delayed order/fill exists.
- Stale, future-dated, mixed-account, mixed-symbol, split-window, duplicate or replayed snapshots pass shape checks.
- Terminal or bridge silently truncates history, pagination, positions, or orders, returns cached data, switches account/server, or reports partial results as successful.
- Legitimate broker corrections/reversals, delayed deals, partial fills, ticket reuse or netting behavior break naive ID/absence assumptions.
- Local process crashes between capture, decision, reservation and audit writes; restore replays an older database/evidence generation and clears a lock/high-water.
- Local owner steals/replaces HMAC key, rewrites DB, drops trigger/tail rows, replaces key and database together, or changes collector binary/config.
- Clock offset, daylight saving, server rollover, broker holiday/session, local clock rollback or host suspend causes wrong freshness/day assignment.
- Position/account data are economically accurate but `Magic=2002` attribution is ambiguous on a netting account with foreign/manual activity; net APEX P&L is therefore wrong.
- Symbol tick and contract values have incompatible units/currencies; `max()` masks the inconsistency. FX conversion is absent from current runtime.
- Denial of service/network outage/terminal restart prevents a fresh snapshot; software continues from cached data instead of stopping.

## Trust boundary and principal abuse cases

| Boundary | Abuse case | Current defense | Residual/required defense |
|---|---|---|---|
| Caller → risk API | Forged valid-looking account/position values | Python types, range checks, thresholds, persisted comparisons | Provenance envelope verified at point of use, not bare args; fail closed. Current code has no such verifier. |
| Caller → rollover API | Advance date with a valid ISO date and arbitrary nonempty string | Monotonic date/gap checks and archive | Verified date authority and monotonic source sequence; authorization reference itself must resolve to verified evidence. |
| Caller → reconciliation | Free dispatched reservation with arbitrary reference/list | Non-empty reference, state filter and DB transaction | Complete scoped evidence persisted and verified; exact intent/account/server/time coverage; no absence on partial history. |
| MT5 terminal → collector | Terminal returns stale/mixed/partial/incorrect values | None implemented | Query status, source freshness, per-surface windows, sequence/cursor, account binding, cross-field consistency; remains local-source trust. |
| Collector → APEX | Caller spoofing, replay, duplicate, local IPC forgery | None implemented | Dedicated identities, OS-authenticated local IPC, strict ACLs, versioned envelope, collector epoch/seq/hash, durable high-water; local authentication only. |
| APEX → filesystem/key | Key exposure, symlink/path substitution, permissive permissions | 32-byte random key and attempted chmod | Fail on unsafe owner/mode/type/symlink; directory ownership, exclusive creation, ACL tests, key rotation/recovery; external anchor for tamper evidence. |
| Process → SQLite/restore | Torn write or rollback removes lock/evidence/high-water | WAL, FULL sync, transactions, append-only triggers | One transaction for evidence+sequence+decision+reservation; crash-point tests; signed/anchored generation and restore requires nondecreasing high-water, otherwise remain locked. |

## Attack trees (compact)

**Obtain an unsafe risk approval**: (a) inject safe-looking false equity/positions directly; or (b) compromise/switch terminal account; or (c) replay stale records; or (d) exploit incomplete capture; then bypass source binding and get accepted data into the risk gate. The current primary path is (a): the API arguments are caller-controlled.

**Release a reservation with an outstanding order**: provide nonempty reference + intent ID → current function writes a local HMAC event and deletes the reservation. The reference is not dereferenced or verified, and the API never proves history coverage. Required control: absence proof over full dispatch-to-capture interval plus live positions/orders, with any unknown state preserving the claim.

**Clear a daily lock**: provide a later date and plausible denominator/current equity → weekday gap may be authorized by any nonempty caller string → daily row is replaced and lock reset. Required control: authoritative date/source high-water and capture-backed opening denominator; a gap without proof cannot reset state.

**Forge local audit history**: read or replace local HMAC key and rewrite database/chain or replace both. HMAC helps detect accidental edits only while key and DB are separated from adversary. Required external key custody/chain-head anchoring or narrow claim: local integrity signal, not nonrepudiation.

## Security objectives and non-objectives

Objectives: prevent untrusted callers from directly choosing risk facts in a future approved architecture; reject incomplete/inconsistent/replayed/stale data; keep state sticky and durable; show evidence class and residual assumptions; retain source-to-decision traceability.

Non-objectives: proving a dishonest broker correct; making a vulnerable host trustworthy via application HMAC; guaranteeing availability; inferring broker-origin authenticity from MT5 GUI state, local timestamps, TLS, IPC, software attestation or test success; authorizing order execution. If the desired objective is broker-origin cryptographic proof, a broker-controlled signing mechanism is required and none is evidenced.

## Residual risk acceptance

The future owner must explicitly state whether trusted-local-terminal observations are sufficient for any restricted research/risk purpose. If the answer is “broker-origin authenticity required,” B and C are insufficient absent independently verified signed-source semantics. No risk-critical residual is accepted by this document. All confidence claims remain bounded by this project-local inspection.
