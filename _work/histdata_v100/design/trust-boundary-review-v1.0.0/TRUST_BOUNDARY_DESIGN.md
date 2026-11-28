# APEX-1M Trust Boundary Design Decision — v1.0.0

**Status:** Design-only; prepared for independent review  
**Baseline:** APEX-1M application v0.4.0; documentation Revision 4.3  
**Execution boundary:** SHADOW_SIM only; G1 BLOCKED; Phase 2.3 NOT AUTHORIZED  
**Application changes:** None

## 1. Decision summary

The current project cannot establish cryptographically authenticated broker-origin state. It contains no MT5/XM adapter, no `.mq4`, `.mq5` or `.mqh` source, no broker-signed snapshot format, no broker public-key/trust-root enrollment, and no authoritative XM/MT5 interface contract describing signed snapshots or complete account/history cursors. In the present implementation every safety-critical broker datum is an ordinary caller argument. Local HMAC records are generated after the values enter the process and prove only that a holder of the local key signed those bytes.

**Recommended design decision for review:**

1. If the requirement is proof that a datum originated at XM/broker infrastructure, fail closed until the broker supplies a verifiable signed protocol or an independently approved equivalent origin-authentication mechanism. No current design may label local-terminal data as cryptographically authenticated broker-origin evidence.
2. For a separately owner-approved future read-only prototype, a restricted local collector may provide **trusted-local-process observations**. Bind those observations to a local account/server identity, capture epoch, strictly increasing sequence, per-surface timestamps, query coverage, and durable hashes; authenticate local IPC and restrict the collector and state-writer identities. This reduces caller substitution and accidental mixing under a stated host/collector trust assumption. It does not prove the broker produced the values or that a compromised terminal/host did not falsify them.
3. For any missing, stale, future-dated, mixed, incomplete, contradictory, replayed, unbound, or unverifiable evidence, reject the risk decision, retain any dispatched reservation, preserve the current drawdown lock, and require operator review. Never infer absence from an incomplete query.

This is a proposed control architecture, not an implementation or owner/release decision. Under the current offline-only restriction, only threat-model work, schemas/interfaces with synthetic fixtures, and offline adversarial tests are possible. No XM/MT5 feasibility probe or integration is authorized here.

## 2. Evidence classes

| Class | Meaning | May satisfy a broker-origin authenticity requirement? |
|---|---|---|
| A — broker-cryptographically-authenticated | Broker signs a canonical payload, with a verifiable key chain, identity binding, validity/sequence rules, and completeness semantics. No such mechanism is evidenced in this project. | Yes, only after the protocol, keys, semantics, and verification are independently established. |
| B — trusted-local-process observation | A restricted local collector reads a local terminal/adapter and authenticates its local IPC/output. | No. It establishes who delivered local bytes under a host trust assumption, not who originated the underlying broker values. |
| C — local HMAC-protected audit | This process HMAC-signs an event after receiving its input; the current chain points to a preceding local HMAC. | No. It establishes local-key possession and post-ingest integrity subject to key/database owner limits. |
| D — caller-provided/untrusted | Function arguments, files, or IPC payloads without a separately verified source binding. | No. This is the current status of account/date/position/market data in the approval API. |

Trust is not upgraded by adding a type annotation, timestamp, hash, TLS/local IPC, sequence number, process attestation, or HMAC after capture. Those can establish format, transport peer, ordering, or local integrity only within their respective assumptions.

## 3. Current trust-boundary map

| Path | Producer → consumer | Trust level | Actual controls in v0.4.0 | Missing validation / caller influence |
|---|---|---|---|---|
| Proposal/reservation | Caller `TradeProposal` and broker context → `evaluate_risk_proposal` → `reserve_apex_position` | D inputs; C local audit | Typed models, finite/range/shape checks, symbol validation, single SQLite slot and proposal fingerprint. `reserve_apex_position` uses its own `BEGIN IMMEDIATE`; the wrapper records the approval/rejection HMAC event afterward in a separate connection/transaction and releases an unsubmitted reservation if audit persistence fails. See `app/risk_engine.py:47-76, 310-361, 367-398`; `app/db.py:966-1008`. | Caller supplies proposal, identity context and every broker field. Reservation and decision-audit event are not one transaction. Hashing/reserving does not authenticate source. |
| Ambiguous/restart reconciliation | Caller-supplied absent-intent iterable/reference → `reconcile_on_restart` or `release_reservation_after_reconciliation` → reservation deletion | D input; C local audit | Non-empty reference, intent string validation, transaction, HMAC event. See `app/db.py:318-385, 1018-1048`. | Caller controls list/reference. No evidence bytes, account/server binding, time window, order/history completeness, sequence or anti-replay check. Dispatched reservation can be released on a fabricated string. |
| Broker date / daily lock | Caller date, equity, floating P&L and optional authorization → `update_daily_equity_only`; risk engine calls it on breach | D inputs; C persisted local state | Canonical ISO date, monotonic date, weekday-gap/max-gap rules, denominator plausibility, rollover archive, sticky same-day lock. See `app/db.py:719-827`; `app/risk_engine.py:94-114, 241-253`. | Caller supplies date, day-start values, current equity and authorization. A valid forward date plus arbitrary nonempty authorization can reset daily state. Plausibility bounds do not authenticate provenance. |
| Account and drawdown | Caller account equity/currency, start equity, APEX floating P&L plus persisted realized net → risk engine | D inputs; C persisted local state | Finite/positive checks, 50% plausibility band, equality with persisted denominator, 2% account/APEX drawdown gate. See `app/risk_engine.py:47-76, 162-177, 207-253`. | Caller-supplied values can drive even the early-lock update. DB persistence makes them durable, not true. |
| Realized P&L/deals | Caller `deal_id`, trade ID, date, net/components/currency/unit → `record_closed_trade_outcome` | D input; C idempotent ledger/audit | Unique IDs, finite fields, explicit components must reconcile, net is not double-booked, trade/date checks and idempotent ledger. See `app/db.py:860-949`. | Caller supplies purported broker facts. Stable broker ID semantics and complete history are not established. A unique local key is not broker authenticity. |
| Floating P&L / positions | Caller `ApexPosition`/`ForeignPosition`, account equity and `apex_floating_pnl` → risk gate | D input | Model/field validation, Magic Number classification, explicit lists, stop geometry, count/netting guards. See `app/models.py:216-245`; `app/risk_engine.py:138-161, 241-253`. | Caller controls list completeness and ownership labels. Missing/foreign/netting positions or manipulated floating P&L can affect risk. |
| Tick and completed bar | Caller proposal and timestamp arguments → risk gate | D input | Positive and not-after-reference checks; age limit; completed bar close-time age. See `app/risk_engine.py:69-73, 162-205`; `app/models.py` proposal/snapshot models. | Source linkage and per-symbol/surface independence are absent. A caller can pair valid timestamps with unrelated/stale quote or bar content. |
| HMAC key and verification | Local filesystem key → `sign_payload`/`verify_hmac` → audit chain | C local key/integrity | Random 32-byte key creation, attempted directory/file modes, canonical JSON, constant-time compare. See `app/config.py:80-144`; `app/db.py:504-600`. | Directory chmod failure is swallowed; existing path owner/symlink/mode are not checked before read. Local owner able to read key/database can forge/rewrite records; chain head is not externally anchored. |
| Symbol currency/economics | Caller symbol-property dictionary and account currency → `validate_symbol_properties` → sizing | D input | Requires explicit positive fields, exact symbol, base currency, volume grid, trade mode FULL and profit currency equal to account currency. See `app/symbol_validator.py:29-88`. | Metadata is caller-supplied, not authenticated. Cross-currency conversion is unsupported. Tick value is not checked against contract size × tick size; mismatch is not refused. |
| Risk sizing | Caller prices, costs and metadata → contract/tick path → max loss per lot | D-derived result | Finite checks, tick alignment, then `max(contract_loss_per_lot, tick_loss_per_lot)`; cost additions and risk cap. See `app/risk_engine.py:286-340`. | No unit/currency conversion path or mismatch tolerance. Taking `max` of inconsistent dimensions is not a proof of conservatism. |

Classes: **A** broker-cryptographically-authenticated; **B** trusted-local-process observation; **C** locally generated HMAC-protected audit/integrity; **D** caller-provided or otherwise untrusted. No current broker field is class A or B in this codebase; the rows marked D remain D until a separately designed collector exists.

## 4. Proposed boundary and data flow

Future review target (not built):

```text
local MT5 terminal / adapter
       │  values + reported identity/time/cursor (origin not cryptographically proven)
       ▼
restricted collector process [OS identity, pinned binary/config, health checks]
       │  authenticated local IPC; collector epoch + sequence; canonical envelope
       ▼
evidence verifier/store ──► risk decision in same durable transaction ──► reservation
       │                                │
       └── local HMAC/hash chain        └── rejection on every trust/consistency failure
```

The collector record must carry, at minimum: schema/version; collector epoch UUID; monotonic sequence and previous-record digest; local receipt monotonic time and UTC time; terminal-reported server/account identities; account currency/mode; each surface's source timestamp and symbol; request/query parameters and covered time/cursor interval; returned counts/page cursors/terminal error/partial flags; canonical payload digest; and an explicit evidence-class label. Sensitive account identifiers need controlled storage and logs should redact credentials. A hash alone does not supply authenticity.

The verifier must reject a record if terminal/server/account identity differs from the pinned enrollment; sequence is repeated, skipped unexpectedly, or below durable high-water; time is future/stale or inconsistent; any subquery failed/truncated; or surfaces cannot be shown to share a coherent capture window. It must store the exact input envelope or durable immutable content-addressed bytes before evaluating, and atomically persist the evidence reference, accepted high-water, decision, resulting risk state, and reservation under one writer transaction. If evidence retention is unavailable or the transaction fails, no approval escapes.

Absence is a high bar. Releasing a dispatched reservation requires a complete, account-bound order/position snapshot and complete deal/order history spanning the original dispatch time through a post-dispatch capture, including pagination/cursors and terminal/bridge health. If the platform cannot prove query completeness, time coverage, or stable correlation of intent to broker identifiers, the claim remains reserved and is escalated. A reference label alone never proves absence.

## 5. Architecture options and recommendation

| Option | Guarantees/threat model | Cannot guarantee / failure modes | Dependencies / complexity | Current restriction |
|---|---|---|---|---|
| A. Broker-signed evidence | A valid signature can authenticate bytes to a broker-controlled signing key; signed identity, time, sequence and completeness claims could resist a compromised local collector modifying a signed payload. | Signature is only as meaningful as broker key custody, signed-field coverage, revocation, time semantics and broker implementation. Does not prove the broker's data is economically correct. No signed snapshot facility or key material is evidenced for this XM/MT5 project. | Broker support, authoritative protocol, trust-root enrollment/rotation/revocation, canonical format, independent conformance/security review. | No implementation or probing allowed; no current capability established. |
| B. Restricted local collector with authenticated IPC | Prevents ordinary callers from substituting payloads if OS identities, executable/config integrity and IPC peer authentication hold. Sequence/high-water, query coverage and point-of-use validation reduce replay/mixing and accidental incompleteness. | Not broker-origin proof. A compromised MT5 terminal, collector, host admin, kernel, clock, or upstream feed may lie. IPC/HMAC only authenticates the local collector. A report of “complete” is not independently true unless interface semantics support it. | Separate least-privilege OS accounts, narrow IPC ACLs, process identity/pinning, read-only interface, schema, durable sequence state, host hardening, recovery and target-host testing. | Offline design/prototype with synthetic input only is compatible; MT5 connectivity is not. |
| C. Remote collector/attestation | Could improve separation of duties, independent logging and tamper resistance if operated by a separately controlled environment. Hardware attestation can bind a measurement to a platform state under a defined trust root. | Attestation proves statements about measured software/platform, not that broker data is true or broker-signed. A remote collector fed by the same local terminal inherits its lies. A remote broker session still needs authoritative broker-origin and completeness semantics. Network partition, clock, credential theft and operator compromise remain. | Separate service/operator, secure enrollment, remote key custody, source interface, network path and availability/SLO, privacy and regulatory review. | Not compatible with this task's no-network/offline boundary; concept only, no deployment. |
| D. Fail closed | If no accepted evidence class satisfies the policy, no new risk approval and no dispatched reservation release occurs. It avoids representing unverifiable state as trusted. | Availability/liveness may be lost indefinitely; existing open risk still requires a safe human/broker operational process outside this software. It does not recover truth by itself. | Low implementation complexity, but potentially high operational/manual-reconciliation burden. Requires explicit owner policy, durable lock/sticky state, safe manual review and documented recovery authority. | Fully compatible; this is the required current posture. |

**Recommendation:** Adopt D as the current gate. Consider B only as a later, explicitly approved local-observation architecture with its evidence class visibly weaker than broker-authenticated. If the product requirement insists on broker-origin authenticity, require A or an independently reviewed equivalent; do not waive the requirement implicitly. C can add operational separation but cannot upgrade source authenticity by itself.

## 6. Residual trust assumptions

Any B/C design still assumes the local terminal/collector reads faithfully, the source interface returns truthful and semantically correct values, the OS and administrator boundary is not compromised, identities are enrolled correctly, clocks are bounded, and durable storage/high-water state cannot be rolled back. HMAC does not protect from an actor with the key and database. Backup restore must preserve evidence and monotonic high-water or keep the system locked pending independently authorized recovery. These assumptions require explicit owner acceptance and independent security review; none are accepted by this document.

## 7. Review status

No architecture established by this project can currently prove broker-origin authenticity. A future broker-controlled signing protocol could provide that property if its fields, key roots, revocation, time, sequence and completeness semantics are independently verified. A local collector or remote attestation layer alone cannot. The design is ready for independent **design review**, not implementation, release, broker integration, or operation. Decisions requiring an owner are listed in `OPEN_DECISIONS.md`. G1 remains BLOCKED. Phase 2.3 remains NOT AUTHORIZED. Execution remains SHADOW_SIM ONLY.
