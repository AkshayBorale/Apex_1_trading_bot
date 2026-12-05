# AR-01 — Independent Journal Witness Provider Feasibility Assessment

**Assessment date:** 2026-12-05  
**Assessment type:** Public vendor-documentation comparison; architecture feasibility only  
**Baseline specification:** B-18 v1.6, commit `c8b02394dd0b4b3b9476461ab9370501b6485669`  
**Branch:** `specification/b17-strict-origin-trust-decision-v1`  
**Status:** AR-01 OPEN / CRITICAL — no provider selected or qualified

## 1. Executive conclusion

Public vendor documentation identifies at least two technically plausible primitives for a single authoritative witness stream:

1. **Google Cloud Spanner, using serializable read-write transactions and a single stream-head row.** Its documentation describes atomic read/write transactions, external consistency and monotonically ordered commit timestamps. It is the strongest documented transactional-ordering candidate in this preliminary comparison.
2. **Amazon DynamoDB, using a single-region table or a deliberately configured multi-region strong consistency (MRSC) global table and conditional writes.** Its documentation describes conditional writes and, for MRSC, synchronous replication before success, strongly consistent reads and conditional writes evaluated against the latest item version. MRSC has important topology and transaction limitations.

These are **candidate primitives, not qualified witnesses**. Neither provider's general database guarantees alone prove the full B-18 witness contract: immutable append-only event history, one unresolved reservation globally, independent administrative trust, non-resettable monotonic history, exact acknowledgement semantics under every failure mode, auditability, and safe disaster recovery. A separate append-only service/API, restrictive IAM, externally controlled trust roots and an independently reviewed recovery model would still be required.

Azure Cosmos DB and Oracle NoSQL also expose useful consistency/conditional-write or transactional primitives, but their documented transaction scope and/or configuration choices make them less compelling for this particular global single-stream witness without additional architecture proof.

**No provider is selected.** Do not deploy, create accounts, configure cloud resources, connect APEX-1M, or implement an adapter from this assessment.

## 2. B-18 witness contract being evaluated

The v1.6 specification requires one immutable witness stream with:
- One stream identity and one enrolled journal identity.
- One global sequence namespace and one unresolved reservation at a time.
- Atomic compare-and-append against the expected witness head.
- Immutable event/idempotency history; same key/same payload returns the original result, while same key/different payload fails closed.
- Durable monotonic anti-rollback state and authenticated readback.
- Cross-client/process/host/failover serialization.
- Authenticated event identities and independently controlled trust roots.
- No new sequence or reservation while an earlier outcome is ambiguous.
- Provider/writer crash, lost-response, stale-process, rollback, failover, partition and concurrency evidence.
- Independent administration from the APEX host, journal writer and ordinary application operator.

The witness is not a broker-origin authenticator, SQLite Tx1 commit oracle, or economic-truth authority.

## 3. Candidate comparison

### 3.1 Google Cloud Spanner — strongest preliminary fit

**Documented properties**
- Default serializable read-write transactions atomically read and write data and provide external consistency. The documentation explains that the serialization order agrees with commit timestamps. [Google Cloud Spanner transactions](https://docs.cloud.google.com/spanner/docs/transactions)
- Google describes external consistency as stronger than linearizability for transactional operations, and documents monotonically ordered timestamps through TrueTime. [TrueTime and external consistency](https://docs.cloud.google.com/spanner/docs/true-time-external-consistency)
- Regional configurations use three read-write replicas across zones and a majority write quorum; multi-region configurations spread replicas across regions and use quorum-based writes. [Instance configurations](https://docs.cloud.google.com/spanner/docs/instance-configurations)
- Backups are externally consistent at a defined version time, but backups can be copied/restored and are still administrative recovery artifacts. [Backups overview](https://docs.cloud.google.com/spanner/docs/backup)

**Possible witness mapping (design hypothesis only)**
- A single stream-head record stores the current sequence, previous event digest and stream identity.
- A read-write transaction reads the expected head, validates the reservation/idempotency constraints, inserts a new immutable event row, and conditionally advances the head atomically.
- The event table is append-only by application design and IAM; the application service exposes only the exact compare-and-append operation.
- A separate security project/organization and independently held key material protect witness administration and event authentication.

**Unproven / required**
- Database transactions do not automatically make event rows immutable against principals with update/delete/schema/admin privileges.
- Need proof that no ordinary application principal or APEX operator can mutate, delete, restore or replace the witness history/head.
- Need an independently administered control plane, break-glass/dual-control, key custody, audit-log export and retention.
- Need to prove backup restore cannot silently roll the active stream backwards; recovery must compare with an independently held monotonic checkpoint or require an authenticated operator recovery process.
- Need to qualify commit acknowledgement/lost-response handling, client retry/idempotency and provider behavior under regional failover/partition.
- Need a production topology, location, IAM policy and provider contract reviewed for the exact service configuration.
- Need measured latency and availability under the intended APEX deployment location; no latency claim is made here.

**Preliminary assessment:** Best candidate for a deeper architecture qualification because the documented transaction-ordering model aligns well with a single global stream head. Not yet qualified.

### 3.2 Amazon DynamoDB — plausible with strict topology restrictions

**Documented properties**
- DynamoDB supports conditional writes, including conditions that must hold for a write to succeed. [Read/write operations](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/read-write-operations.html)
- AWS documents optimistic concurrency through conditional writes and atomic item updates. [Concurrent updates](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/BestPractices_ImplementingVersionControl.html)
- Current global-table documentation describes multi-region strong consistency (MRSC): writes synchronously replicate to at least one other Region before success; strongly consistent reads return the latest item version; conditional writes evaluate against the latest version. MRSC has constrained topology and does not support transactional operations. [Global tables](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/V2globaltables_HowItWorks.html)

**Possible witness mapping (design hypothesis only)**
- Use one item as the authoritative stream head, with conditional update on expected sequence/head digest.
- Use a separate immutable event record per reservation/sequence, guarded by a service that enforces idempotency and append-only semantics.
- If MRSC is chosen, its supported replica/witness topology and operational constraints must be fixed before design; no assumption of arbitrary multi-region failover is allowed.

**Unproven / required**
- MRSC does not support transactional operations; the design must not assume an atomic multi-item event insert plus head update. A single-item encoding or another formally atomic design would need separate review.
- MREC is not acceptable for a global monotonic witness without a strict single-writer-region design and failover proof: AWS documents asynchronous replication and possible last-writer-wins conflict resolution.
- A conditional item update does not itself create immutable append-only event history.
- Need provider-admin separation, IAM restrictions, backup/restore anti-rollback, audit retention, key custody and exact lost-response/idempotency semantics.
- Need prove global one-outstanding-reservation semantics across every client and failover path.

**Preliminary assessment:** Plausible alternative, especially if single-item append semantics can satisfy the complete protocol. MRSC has attractive documented consistency properties but its no-transaction limitation is material. Not qualified.

### 3.3 Azure Cosmos DB — possible, but transaction scope matters

**Documented properties**
- Cosmos DB offers configurable consistency levels; strong consistency is distinct from weaker levels. [Consistency levels](https://learn.microsoft.com/azure/cosmos-db/consistency-levels)
- Transactional batch provides ACID operations within the same logical partition key. [Transactional batch](https://learn.microsoft.com/en-us/azure/cosmos-db/transactional-batch)

**Unproven / required**
- Need exact account consistency mode, region topology, failover behavior and strong-read/write semantics for the selected deployment.
- Transactional batch is scoped to one logical partition key; stream identity, head and event records must fit that scope or another atomic design must be proven.
- Need immutable event enforcement, privileged-admin separation, backup/restore anti-rollback, audit and key-custody evidence.
- Need provider-specific tests for conditional concurrency, idempotency, failover, stale clients and lost responses.

**Preliminary assessment:** Technically possible but no advantage over Spanner is established in this assessment. Not qualified.

### 3.4 Oracle NoSQL — possible conditional-write primitive, insufficient evidence for this global witness

**Documented properties**
- Oracle NoSQL supports conditional puts, including create-only and version-matched updates. [PutRequest API](https://docs.oracle.com/en/database/other-databases/nosql-database/26.1/java-sdk/oracle/nosql/driver/ops/PutRequest.html)
- Oracle NoSQL documentation describes configurable consistency and durability policies. [Transactions](https://docs.oracle.com/en/database/other-databases/nosql-database/25.1/concepts/transactions-nosql.html)

**Unproven / required**
- Need the exact managed-service offering, region/failover topology and configured durability/consistency policy; the reviewed docs include Oracle NoSQL product/API documentation and do not by themselves qualify the target cloud service.
- Need atomic stream-head/event append design, append-only enforcement, cross-region failover semantics, anti-rollback recovery, administrative separation and independently retained audit history.
- Need confirm that the chosen provider deployment is not under the same administrative trust domain as the APEX host/operator.

**Preliminary assessment:** Conditional write/version primitives are relevant, but available evidence is insufficient to rank it as a qualified witness. Not qualified.

## 4. Important exclusions and unsafe shortcuts

1. **Do not use asynchronous multi-region replication as if it were one linearizable global sequence.** AWS documents asynchronous replication and conflict behavior for MREC; that is not the same as a single globally serialized append authority.
2. **Do not treat a database transaction as append-only immutability.** An administrator or privileged principal may still update/delete rows, alter schema or restore an older backup unless the control plane and recovery process prevent it.
3. **Do not let the APEX host own the witness administrator credentials.** That collapses the independent trust boundary.
4. **Do not let an ordinary coordinator choose the next sequence from a local counter.** The authoritative service must atomically enforce the expected head and reservation constraints.
5. **Do not automatically fail over to a second independently writable stream.** There must remain one stream identity and one serialization authority.
6. **Do not treat provider timestamps alone as a substitute for the sequence/event chain.**
7. **Do not claim provider qualification from documentation alone.** Provider contracts, selected configuration, IAM, audit, restore and fault-injection evidence are mandatory.

## 5. Recommended evaluation order (not a provider selection)

1. **Evaluate Spanner first** as the reference candidate for the exact single-stream compare-and-append transaction and external-consistency requirements.
2. **Evaluate DynamoDB MRSC second** only if the one-item/no-transaction constraint can be made to satisfy the exact append and idempotency protocol without splitting atomic state.
3. Keep Cosmos DB and Oracle NoSQL as alternatives only if deployment, commercial or operational constraints make the first two unsuitable.
4. Do not choose based on familiarity, proximity to the existing VPS, low cost or advertised availability alone. Administrative independence and anti-rollback evidence take precedence.

This ordering is a research priority, not approval to use Google Cloud or AWS.

## 6. Mandatory qualification proof package before provider selection

For the exact provider, account/project/tenant, region topology and service version, obtain and independently review:

- Legal entity/service identity, account ownership, support and contractual terms.
- Administrative separation: separate organization/project, owner identities, MFA, break-glass, dual control and prohibition of APEX-host-held administrator credentials.
- Key custody: external trust-root enrollment, key rotation/revocation, signing/verification scope and audit.
- Append-only enforcement: service API and IAM that permit only canonical append/compare-and-append; no update/delete/truncate/restore path for ordinary identities.
- Atomicity: one request/transaction enforcing expected head, sequence, reservation uniqueness, event insertion and idempotency outcome, or a rigorously reviewed single-item alternative.
- Readback: authenticated strong read of exact event/head and original result after timeouts or lost responses.
- Durability: precise successful-acknowledgement semantics, replica/quorum model and service-specific failure assumptions.
- Anti-rollback: restore/backup rollback cannot silently become authoritative; independent checkpoint and recovery procedure.
- Failover: single writer authority, region/zone loss, network partition, stale process and fencing proof; no split brain or stream fork.
- Audit: independent retention/export of administrative actions and witness event history.
- Fault evidence: concurrent append, duplicate same-payload, same-key/different-payload, lost response before/after commit, stale replica, backup restore, rollback, failover, partition, account compromise and operator misuse.
- Operational evidence: latency distribution, availability behavior, rate limits, quotas, cost, region support, retention, deletion policy and incident response.

A provider is accepted only after all critical criteria pass. A failed or ambiguous criterion leaves AR-01 OPEN / CRITICAL and B-18 BLOCKED.

## 7. Decision required from the project owner

No provider has been selected. The next owner decision should be whether to authorize a **provider-specific, non-deploying architecture qualification** for Google Cloud Spanner as the first candidate, with DynamoDB MRSC retained as a comparison alternative.

That authorization would permit only deeper documentary design and a proof plan. It would not authorize creating cloud resources, connecting services, writing integration code, changing schemas, running cloud tests, or altering the APEX runtime.

## 8. Current status and authorization

- AR-01: OPEN / CRITICAL — no provider selected or qualified.
- B-17: BLOCKED — Class A broker-origin evidence remains unproven.
- AR-06: OPEN / HIGH — exact database schema allowlist/canonicalization and implementation evidence remain outstanding.
- B-18 / G1: BLOCKED.
- Operating mode: SHADOW_SIM ONLY.
- Implementation readiness: NOT READY.

This is public-documentation research and architecture analysis only. No cloud account, service, resource, endpoint or credential was accessed. No provider API, SDK, integration, test, benchmark, deployment or runtime change was performed. This is not an independent third-party security audit.
