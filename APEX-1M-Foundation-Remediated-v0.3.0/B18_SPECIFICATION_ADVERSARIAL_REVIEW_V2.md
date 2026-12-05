# B-18 Recovery Publication Protocol — Adversarial Review v2

**Review target:** `specification/b18-recovery-publication-protocol-v2`  
**Exact target commit:** `9f8a6ae47527e72e684acd72bba25c686f1d9a39`  
**Target specification:** `B18_RECOVERY_PUBLICATION_PROTOCOL_SPECIFICATION.md`, draft v1.1  
**Review type:** Fresh adversarial document/source inspection by the ChatGPT assistant; **not a third-party security audit**.  
**Execution status:** No code was executed. No crash-injection, filesystem, concurrency, or dynamic adversarial tests were run.

## 1. Verdict

**NOT ACCEPTED — AR-01 remains OPEN / CRITICAL.**

The v1.1 change from automatic truncation to fail-closed handling is directionally safer, but it does not solve the complete-frame truncation/rollback case. A previously complete, fsynced final journal frame can disappear in its entirety before manifest publication. The resulting journal is a valid shorter prefix, not an incomplete tail. The current manifest and monotonic anchor can still agree with that shorter prefix. Recovery then sees the committed database receipt but no journal entry and §9.2 directs it to allocate the next sequence. That can reuse the sequence consumed by the lost durable frame.

One additional High finding is raised for the protected-state hash boundary. Two other earlier findings are materially improved, but not dynamically validated. No B-18 finding is closed by this document review.

## 2. Findings

| ID | Severity | Status | Finding |
|---|---|---|---|
| AR-01 | **Critical** | **OPEN** | Whole-frame journal truncation remains indistinguishable from append-not-yet-performed; sequence reuse remains possible |
| AR-06 | **High** | **OPEN** | Protected-state hash does not explicitly exclude the newly introduced authorization-consumption and Tx2 lifecycle records |
| AR-02 | High | Design disposition improved; unvalidated | Manifest-ahead/anchor-behind now fails closed; operator recovery is unspecified and availability can remain blocked |
| AR-03 | High | Design disposition improved; unvalidated | Tx2 now has a signed terminal record, but schema/canonicalization/key lifecycle and crash behavior still need implementation proof |
| AR-04 | High | Design disposition improved; scope question remains | ACCEPTED is volatile and nonce consumption is tied to Tx1; global-vs-per-DB nonce uniqueness remains open |
| AR-05 | Medium | Design disposition improved; unvalidated | Fixed inventory and global READY semantics are clearer; inventory authority and partial-progress behavior need proof |

### AR-01 — Critical: complete-frame truncation still permits journal sequence reuse

**Relevant specification:** §§3.3 (I-05/I-08), 9.2, 10.2–10.4, 13, 16.2 and 16.4.

The new §10.3 fails closed when the final frame is incomplete or ambiguous. That protects against a visible partial prefix/payload. It does not protect against loss of the entire final frame at a frame boundary.

Concrete indistinguishable histories:

**History A — crash before journal append**
1. Tx1 commits business mutation and receipt R.
2. Process crashes before writing the journal frame.
3. Journal ends at valid sequence N-1; manifest and anchor also record N-1.
4. Startup sees R with no journal entry and appends it at N.

**History B — durable append subsequently rolled back**
1. Tx1 commits the same business mutation and receipt R.
2. The complete authenticated journal frame for R at sequence N is written and fsynced.
3. Before manifest publication/anchor advancement, storage rollback or truncation removes the entire final frame, restoring the journal to the exact prior byte length.
4. Manifest and anchor still record N-1.
5. Startup sees exactly the same visible state as History A: a valid journal ending at N-1, manifest/anchor at N-1, and receipt R without a journal entry.
6. §9.2 permits append at N, reusing the sequence already consumed by the formerly durable frame.

The missing frame leaves no partial bytes, so §10.3's incomplete-tail rule does not trigger. The manifest/anchor pair cannot detect this because both are intentionally unchanged until after journal publication. The current state therefore cannot distinguish A from B.

**Required closure direction:** an independently durable append-intent/high-water witness must be committed before or atomically with the journal append and bind at least the journal identity, sequence, receipt ID, predecessor tail hash and exact frame/payload digest. Recovery must consult that witness and either reconstruct the exact reserved frame at the same sequence or fail closed; it must never allocate that sequence to another receipt. The witness's own rollback resistance, CAS semantics, key custody, crash ordering and recovery rules must be specified and adversarially reviewed. A bare integer high-water counter is insufficient because it does not bind the reserved sequence to the exact receipt/frame.

Alternative: if no independently trustworthy witness is available, the protocol must fail closed whenever a committed receipt is absent from the journal and the history cannot prove that its sequence was never durably reserved. The present protocol has no evidence capable of making that distinction.

The owner-approved D2 wording and any change to the point at which a sequence becomes durably reserved may require an explicit owner decision. Do not silently reinterpret D2.

**Acceptance test gap:** §16.4 mentions post-fsync tail truncation, but does not specify a separate whole-frame truncation to the exact previous frame boundary and the expected fail-closed/reconstruction result. Add this exact scenario to the mandatory crash matrix.

### AR-06 — High: protocol metadata is not fully excluded from protected-state hashing

**Relevant specification:** §§5.4–5.6 and §8 steps 9–11.

Section 5.4 says that receipts, journal, manifest and SQLite sidecars are excluded from the protected business-state hash. It does not explicitly exclude the newly introduced authorization-consumption records (§5.6) or terminal lifecycle records (§5.5).

Section 8 computes the successor protected-state hash at step 9, then constructs/inserts the receipt and authorization-consumption record at steps 10–11. Tx2 later inserts the terminal lifecycle record. If either new record table is included in the protected table allowlist, the database hash changes after the receipt's successor hash was computed. The Tx1 post-commit verification can then fail, or Tx2 can change the database state without a corresponding business successor receipt.

If these tables are intended to be excluded, the normative hash boundary must say so explicitly and require independent authentication of those records. “Protected business-state tables” is not a sufficiently precise exclusion rule for the new protocol metadata.

**Required closure:** explicitly enumerate all protocol metadata excluded from the business-state hash, including transition receipts, authorization-consumption records, terminal lifecycle records, journal/manifest metadata and any associated indexes/tables. Define whether schema metadata for these tables is included or excluded. Add tests proving that inserting Tx1/Tx2 protocol records does not alter the business-state hash, while tampering with each record is still detected by its own signature, uniqueness constraints and reconciliation rules.

### AR-02 — High: manifest/anchor crash window

**Relevant specification:** §11.3–11.4 and §13 rows 15–16.

The v1.1 policy is conservative: publish the manifest first, then advance the independent monotonic anchor; if startup observes disagreement, fail closed rather than auto-advancing either side. This removes the previous unsafe automatic reconciliation ambiguity, assuming the anchor really is independent, monotonic and CAS-enforced.

However, operator recovery is only described at a high level. The operator authority, provider audit/history evidence, exact completion/rejection actions and durable audit record remain unspecified. This is an availability/operational blocker, not evidence that the current conservative rule silently repairs state.

**Disposition:** design direction improved; retain as an implementation-readiness prerequisite. Do not describe this as fully solved or dynamically proven.

### AR-03 — High: Tx2 terminal lifecycle record

**Relevant specification:** §§5.5, 6.2–6.3, 8 step 17, 12.1 and 13 rows 18–20.

The append-only authenticated terminal record is a meaningful improvement over mutable consumed/finalized flags. It binds the receipt, journal entry and manifest, and gives Tx2 a clear retry result.

Remaining details include canonical serialization/signature input, exact unique constraints and foreign-key behavior, signing-key enrollment/rotation/revocation, and the trusted-read conditions under which absence of a terminal record proves Tx2 did not commit. These are acknowledged as unimplemented and partly deferred to B-17/schema work.

**Disposition:** materially improved at design level; not implementation-validated.

### AR-04 — High: authorization/nonce semantics

**Relevant specification:** §§5.6, 6.2, 8, 13 and 19 item 8.

Making ACCEPTED volatile and committing nonce consumption in Tx1 resolves the previous durable-ACCEPTED ambiguity for the defined issuer/database scope. Same-operation retries can resolve to the committed receipt; a different operation using the consumed nonce is rejected.

The specification explicitly admits that the uniqueness constraint is per issuer/nonce/database. If the issuer intends global single-use across databases, this design does not provide it without a separate global issuer ledger.

**Disposition:** core lifecycle ambiguity improved. Owner/issuer must confirm nonce scope before implementation. Do not claim global single-use.

### AR-05 — Medium: multi-database recovery

**Relevant specification:** §§7.4, 12.1, 13 rows 21–24 and 14.2.

The fixed enrolled-database inventory, all-database READY gate, and persisted journal progress with no partial global manifest are clearer. The recovery process can rescan and reuse already-appended valid journal entries after restart.

The exact trusted source/version of the enrolled-database inventory, enrollment changes during service lifetime, and dynamic proof of partial recovery remain open. The report's earlier conclusion remains: no multi-database atomicity is claimed.

**Disposition:** materially improved at design level; not implementation-validated.

## 3. Editorial issue

Section 5.1 rule 8 currently reads “Receipt rows are excluded. from protected business-state hash”. Correct the stray period when the next authorized specification revision is prepared. This is not a security finding.

## 4. Evidence limits

- Reviewed the exact v1.1 specification at commit `9f8a6ae47527e72e684acd72bba25c686f1d9a39`.
- Compared its claims to the prior AR-01–AR-05 report and inspected the relevant existing application source at that commit.
- No implementation of the new receipt/journal/manifest service was found in the inspected source package; the specification itself states it is documentation only.
- No code was executed and no dynamic crash, truncation, filesystem, concurrency or recovery test was run.
- This is a fresh assistant adversarial pass, not a separate third-party auditor's report.

## 5. Required next action

1. Keep AR-01 OPEN / CRITICAL. Do not accept v1.1 as implementation-ready.
2. Resolve the complete-frame truncation ambiguity with an independently durable, receipt-bound append reservation/witness, or an equally strong mechanism. Specify the witness's own crash and rollback model.
3. Resolve AR-06 by making the protected-state hash boundary explicit for every new protocol metadata table.
4. Confirm nonce scope and define the operator recovery authority for manifest/anchor disagreement.
5. Revise the specification once, then request a fresh review of the exact resulting commit. Do not implement while the architecture remains unapproved.

## 6. Authority and safety

- B-18: **BLOCKED**.
- G1: **BLOCKED**.
- Operating mode: **SHADOW_SIM ONLY**.
- No implementation, test/code changes, schema migration, Phase B, Phase 2.3, DEMO, live execution, broker/MT5/XM connectivity, VPS/SSH/Wine/systemd changes, or safety-gate changes are authorized.
- This report does not authorize implementation or change any existing owner decision.
