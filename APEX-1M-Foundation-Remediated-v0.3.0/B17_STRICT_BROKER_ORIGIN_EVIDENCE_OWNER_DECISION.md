# B-17 Owner Decision Record — Strict Broker-Origin Evidence Standard

**Decision ID:** B17-OD-01  
**Decision status:** OWNER-APPROVED BY EXPLICIT CONTINUATION OF THE RECOMMENDED OPTION  
**Decision scope:** Evidence admissibility for future automated risk approvals and dispatched-intent reconciliation  
**Basis:** The project owner accepted the recommendation to require strict broker-origin authenticity for automated risk approval. This record interprets that acceptance narrowly and does not claim that XM currently offers the required interface.

## 1. Decision

APEX-1M SHALL require **cryptographically authenticated broker-origin evidence** for every broker/account state datum that can materially affect an automated risk approval, capital-protection decision, daily drawdown state, exposure decision, or automated release of a dispatched-intent reservation.

An evidence item qualifies only when its canonical payload is authenticated by a broker-controlled signing authority, or by an independently reviewed equivalent whose trust root and source authority are demonstrably outside the local APEX host/terminal/collector trust domain.

The following are NOT equivalent and MUST NOT satisfy this requirement:
- Local HMAC generated after data enters APEX or a local collector.
- A locally generated signature, checksum, hash chain, database record or audit event.
- TLS or authenticated transport to a terminal/API without an authenticated broker-origin payload and field semantics.
- MT5 terminal-reported values, process identity, IPC authentication or local collector attestation alone.
- A remote collector or hardware attestation fed solely by the same local terminal.
- A caller-supplied reference, timestamp, sequence, completeness flag or absence assertion.

These mechanisms may protect local integrity or authenticate a local process. They do not establish that the broker originated the underlying values.

## 2. Required broker-origin protocol evidence

Before any source can be admitted, an independently reviewed evidence package MUST establish:

1. **Authority and trust root:** Who controls the signing key; authoritative key-distribution path; identity binding to broker, server and account; enrollment ceremony; and independent validation of the trust root.
2. **Key lifecycle:** Key identifiers, rotation, overlap, expiry, revocation, compromise response, historical verification and algorithm agility.
3. **Canonical signed payload:** Versioned canonical encoding; exact signed fields; domain separation; signature coverage; rejection of unknown fields/versions; and immutable raw-payload retention.
4. **Identity and scope:** Broker/company, server/environment, account identity, account mode, currency and any account-specific scope, all cryptographically bound to the signed payload.
5. **Freshness and anti-replay:** Broker-authenticated time or an independently bounded time contract, monotonic sequence/epoch, durable high-water, duplicate/replay rejection and rollback recovery.
6. **Completeness:** Explicit query scope, all pages/cursors, completion/error/partial-result semantics, stable snapshot/capture window, history coverage, late corrections and authoritative absence semantics.
7. **Economic semantics:** Definitions for equity, balance, floating P&L, commissions, swaps, fees, conversion, contract/tick values, trading date and day-start denominator.
8. **Independent conformance:** Vendor/broker documentation, representative signed samples, negative samples, key-rotation/revocation samples, completeness/partial-result cases, and independent cryptographic and semantic review.

A signature authenticates the signed statement to the enrolled key; it does not prove that the broker's valuation or economic statement is objectively correct. Economic semantics and reconciliation remain separately reviewable.

## 3. Evidence classes and permitted use

| Class | Description | Automated risk approval |
|---|---|---|
| A — broker-cryptographically-authenticated | Broker-controlled signed payload with verified trust chain, identity, freshness, anti-replay and completeness semantics | Eligible only after all required protocol, semantic and independent-review gates pass |
| B — trusted local observation | MT5/local collector observation authenticated to a restricted local process | NOT eligible; may be retained for shadow diagnostics only |
| C — local integrity evidence | Local HMAC, hash chain, signed local audit, local database integrity | NOT eligible; local tamper evidence only |
| D — caller-supplied or synthetic | API arguments, fixtures, synthetic replay, test values | NOT eligible; synthetic/offline testing only |

No class B/C/D record may be relabelled, promoted or represented as broker-authenticated evidence by combining it with local signatures, remote storage or attestation.

## 4. Fail-closed behavior

Until Class A evidence is established and accepted:
- No new automated risk approval may be issued from broker/account state.
- No daily rollover, day-start denominator, drawdown reset or exposure clearance may be inferred from local time or caller-provided values.
- A dispatched/open reservation MUST remain unresolved unless complete Class A evidence proves its terminal broker state over the required interval.
- Missing, stale, partial, contradictory, unverifiable or unavailable evidence produces UNKNOWN/REJECTED and preserves the relevant lock/reservation.
- Existing SHADOW_SIM synthetic research may continue only under its separate explicit safety constraints; it must not be described as broker-authenticated or used to justify live readiness.

A local collector may be designed later for shadow diagnostics only. That does not waive this decision or authorize broker/MT5 connectivity.

## 5. Decision ownership and change control

This decision is the current owner policy. Replacing it with a weaker evidence class requires a new explicit owner decision, a documented threat-model delta, quantified residual risks, independent security review and updated acceptance criteria. A weaker class cannot be adopted implicitly for convenience, availability or demo scheduling.

The decision does not assert that XM provides signed snapshots or any particular API. Availability remains UNKNOWN until authoritative evidence is supplied and independently validated.

## 6. Relationship to B-17, B-18, AR-01 and AR-06

- **B-17 remains BLOCKED:** the broker-origin protocol, trust root, key lifecycle and completeness semantics are not evidenced.
- **AR-01 remains OPEN / CRITICAL:** independent witness/provider trust, administrative independence, monotonicity, durability and anti-rollback qualification remain required for the B-18 journal.
- **AR-06 remains OPEN / HIGH:** explicit business-state allowlist, canonical serialization, protocol-schema fingerprint and migration continuity still require implementation and independent evidence.
- The broker-origin trust decision does not substitute for the independent journal witness; the two trust domains and their authorities MUST remain separately identified and reviewed.
- No finding is closed by this decision record.

## 7. Authorization boundary

Documentation and decision recording only. This record does NOT authorize source changes, tests, schema migrations, provider integration, XM/MT5 access, terminal/EA/bridge work, deployment, VPS/SSH/Wine/systemd changes, Phase B, Phase 2.3, DEMO, live execution, or changes to PR #1 / PR #3.

**Current gate:** B-17 BLOCKED; B-18 BLOCKED; G1 BLOCKED; SHADOW_SIM ONLY; implementation NOT READY.
