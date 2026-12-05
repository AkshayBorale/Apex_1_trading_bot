# B-18 v1.2 — Architecture Owner Decision Record

**Recorded:** 2026-12-05  
**Basis:** The architecture owner replied “proceed” to the explicit request for approval of the seven design decisions listed in the witness design refinement §9.  
**Scope:** Architecture direction for specification v1.2 only. This record does not authorize implementation.

## Decisions recorded

| ID | Decision | Recorded outcome |
|---|---|---|
| OD-01 | D2 sequence reservation point | Approved: sequence is irrevocably consumed at durable independent witness reservation under rank 4 |
| OD-02 | Independent append witness | Approved as architecture direction, subject to B-17 trust/provider qualification |
| OD-03 | Exact-byte suffix restoration | Approved only for a contiguous missing final suffix when local journal is an exact witness-history prefix and every committed Tx1 receipt/DB chain is freshly verified |
| OD-04 | AR-06 hash boundary | Approved: explicit versioned business-table allowlist; protocol metadata excluded from business hash and independently authenticated/schema-verified |
| OD-05 | Nonce scope | Per issuer/database identity, following the recommended per-DB scope; global single-use is not claimed |
| OD-06 | Witness authority boundary | Approved: witness attests durable sequence/frame reservation and event history, not SQLite Tx1 commit or broker-origin authenticity |
| OD-07 | Serialization/availability trade-off | Approved: one unresolved global reservation, rank-4 serialization and remote durability round trip; no batching/pipelining/multiple outstanding reservations without separate review |

## Interpretation and limits

The owner’s “proceed” is recorded as approval to incorporate the recommended design choices into the architecture specification. The nonce scope is recorded as per issuer/database identity because that was the explicit recommendation accompanying the approval request; no global issuer ledger is authorized.

This is not approval of:
- any specific witness provider or vendor;
- production trust roots, key custody or administrative model;
- source implementation, test/code changes or schema migration;
- provider integration, runtime/deployment changes or VPS operations;
- Phase B, Phase 2.3, DEMO or live execution;
- broker/MT5/XM connectivity or live-order capability;
- closure of AR-01, AR-06, B-17, B-18 or G1.

## Remaining gates

- B-17 must approve and qualify witness identity, administrative/storage independence, key custody, enrollment/rotation/revocation, audit retention and rollback resistance.
- The v1.2 specification requires fresh adversarial review of the exact commit.
- Dynamic crash, corruption, concurrency, provider failover and clean-checkout evidence remain mandatory after separate implementation authorization.
- AR-01 remains OPEN / CRITICAL.
- AR-06 remains OPEN / HIGH.
- B-18 and G1 remain BLOCKED.
- SHADOW_SIM ONLY.

No implementation authority is created by this decision record.
