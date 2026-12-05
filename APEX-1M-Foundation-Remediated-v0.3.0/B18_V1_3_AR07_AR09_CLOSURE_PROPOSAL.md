# B-18 v1.3 — Focused AR-07 / AR-08 / AR-09 Closure Proposal

**Base specification:** `b30037b895cb07697e137c98d94c7a772199834a` (v1.2)  
**Related review:** `2cbb8b38c7921b2f8bd6d7555806eb1b006a66df`  
**Proposal branch:** `proposal/b18-v1-3-ar07-ar09-closure`  
**Status:** Proposed architecture amendment for owner decision; NOT incorporated into the normative specification.  
**Authority:** No implementation, schema, provider, test/code, deployment or safety-gate authorization.

## 1. Purpose and constraints

This proposal addresses only AR-07, AR-08 and AR-09 from the v1.2 adversarial review. It preserves D1–D5 and OD-01–OD-07 unless the owner explicitly selects an alternative below.

The proposal does not select a witness provider, define production trust roots, close B-17, claim AR-01/AR-06 closure, or authorize implementation.

## 2. AR-07 — Restoration crash during partial local write

### 2.1 The precise gap

v1.2 permits restoration only when the local journal is an exact witness-history prefix ending at a frame boundary. It then prohibits recovery when partial final bytes are present. A crash during an allowed restoration write can leave exactly such a partial final frame. v1.2 does not define a safe continuation path.

### 2.2 Two policy choices — owner decision required

**Option A — Proof-bound exact-suffix continuation (recommended for automatic recovery)**

Permit a partial final frame only when it is proven to be the byte-for-byte leading prefix of the one exact, already-reserved next frame in authenticated witness history. This is not general torn-tail repair and does not authorize truncation or rewriting.

Conditions, all mandatory:
1. The authenticated witness stream history is complete and its head is valid.
2. There is exactly one unresolved reservation, for sequence N, with complete canonical frame bytes and digest retained by the witness.
3. Every complete local frame is byte-identical to the corresponding witness frame, forming an exact prefix through N-1.
4. The local partial tail length k satisfies 0 < k < frame_length, and every local tail byte equals the first k bytes of the exact reserved frame N.
5. The partial tail starts exactly at the end offset of frame N-1. There are no extra bytes, overlapping writes, middle gaps, forks, alternate reservations or stream aliases.
6. The coordinator freshly verifies the Tx1 receipt, authorization-consumption record, enrolled DB identity/role, protected business-state hash and complete per-DB predecessor/successor chain under §21.4.
7. Manifest and anti-rollback anchor state do not conflict with the witness reservation or the verified journal prefix. Any disagreement outside the expressly permitted stale-manifest case remains FAILED_CLOSED.
8. Startup singleton and rank 4 exclude every other writer for the complete resume operation. No callbacks acquire rank 3 or lower locks while rank 4 is held.
9. Recovery appends only bytes [k, frame_length) from the witness's exact frame. It MUST NOT truncate, rewrite, replace or normalize the existing k bytes.
10. Recovery fsyncs, rereads and verifies the complete frame byte-for-byte, including framing, digest, signature, sequence, predecessor and receipt bindings.
11. A crash at any byte offset is recoverable by repeating the same proof and appending only the still-missing suffix. No new sequence, reservation or frame is created.

If any condition fails, remain FAILED_CLOSED and preserve all evidence. There is no arbitrary tail truncation, repair, sequence reuse, baseline reset or operator-blessable local byte.

Event progression for this option is specified in §3 below. A partial write is recorded as an observation; the witness never claims to have observed the local file itself.

**Option B — Preserve strict frame-boundary fail-closed policy (no automatic partial-tail recovery)**

Keep v1.2's rule that every partial final frame remains FAILED_CLOSED. Explicitly acknowledge that a crash during restoration can require authenticated operator recovery and may prevent automatic service recovery. Remove any assertion that restoration is automatically crash-idempotent across a crash during local frame writing. Define the operator evidence, authority, preservation and no-sequence-reuse procedure separately before implementation.

Option B is more conservative in automatic file mutation, but deliberately accepts an availability/recovery dead end pending operator intervention. It must not be described as a complete automatic restoration protocol.

**Recommendation:** Option A, but only if the owner explicitly approves this narrowly bounded expansion beyond OD-03's current frame-boundary-prefix condition. If the owner does not approve it, select Option B and retain the strict prohibition.

### 2.3 Required restoration write primitive

Whichever option is selected, implementation must use a single-writer append primitive under startup singleton + rank 4. It must:
- capture and validate the expected starting file offset;
- prevent a second writer from interleaving bytes;
- handle short writes without assuming one write call writes the entire frame;
- track only the number of bytes actually written in the current attempt;
- fsync and reread before emitting completion;
- never treat a successful write return alone as durable confirmation.

The target filesystem's append, fsync and crash behavior remains a qualification prerequisite. This proposal does not claim POSIX or SQLite guarantees on an unqualified target.

## 3. AR-08 — Immutable restoration event identity and retry semantics

### 3.1 Event identity

Every witness event MUST have:
- `stream_id`;
- `journal_id`;
- `sequence`;
- `reservation_id`;
- `receipt_id` and receipt digest;
- exact frame digest and frame length;
- `event_type`;
- `recovery_attempt_id` where event is restoration-related;
- `event_id` (stable idempotency key);
- previous witness event hash / expected witness head;
- observed local journal byte length and relevant frame offset;
- authenticated coordinator identity, provider generation/time and event reason.

Use a canonical deterministic event ID:
`H(domain_separator || stream_id || journal_id || sequence || reservation_id || event_type || recovery_attempt_id)`.

The exact hash, encoding, domain separator and version must be frozen before implementation. Provider uniqueness is enforced on (stream_id, event_id). Reuse of an event ID with different canonical bytes is a hard conflict and fails closed.

### 3.2 Event transition model

For each reservation, witness history is append-only. Legal restoration events:
- `RESTORE_DETECTED`: startup has authenticated the reservation and recorded the exact local state observed.
- `RESTORE_STARTED`: one attempt is authorized to restore or continue that reservation.
- `RESTORE_PROGRESS`: optional, append-only observation of a verified exact-prefix byte offset; not a claim of durability unless fsync/readback has occurred.
- `RESTORE_RESUMED`: a new process/attempt continues the same reservation after proving the existing local bytes against the exact witness frame. Required if Option A is selected.
- `RESTORE_COMPLETED`: coordinator attests complete exact bytes were fsynced, reread and verified.
- `RESTORE_BLOCKED`: optional immutable event recording a failed proof condition; does not resolve or release the reservation.

No event is edited or deleted. The original `LOCAL_APPEND_CONFIRMED` remains immutable and is never reused to represent restoration.

### 3.3 Retry and attempt rules

- A retry of the same provider request with the same event ID and byte-identical payload returns the original event result.
- Same event ID with different payload is a security conflict and fails closed.
- A new process must create a new recovery_attempt_id, linked to the prior attempt ID and prior terminal/last event hash. It cannot impersonate the prior process or mutate its event.
- A new attempt may continue the same unresolved reservation only after repeating all applicable witness, local-journal and Tx1/DB proofs.
- At most one active restoration attempt may be authorized for a reservation. The witness serializes attempt acquisition with compare-and-append.
- Only one RESTORE_COMPLETED event is permitted per reservation. A duplicate exact request returns the existing event; a conflicting completion is rejected.
- RESTORE_BLOCKED does not authorize a new reservation or release sequence N.
- Reservation N remains unresolved until the required local append/restore confirmation is authenticated and the existing manifest/anchor and Tx2 protocol has reached its defined terminal condition. The exact point at which the witness considers the reservation resolved must be specified in the normative amendment; it must not be inferred from an event name alone.

## 4. AR-09 — Immutable witness stream namespace

### 4.1 One stream for one enrolled inventory

Define one immutable `stream_id` for the complete enrolled database inventory and its single global journal. It is not caller-selected per request.

The stream enrollment record MUST bind:
- stream_id and stream format/version;
- immutable journal_id and genesis/checkpoint identity;
- enrolled database inventory identity and inventory version/hash;
- canonical database identities and roles;
- witness provider identity and trust/key identifiers;
- anti-rollback anchor identity;
- hash-chain and canonical frame format versions;
- enrollment authority and authenticated enrollment record.

Any change to the enrolled inventory, journal genesis/checkpoint or stream identity requires a separately authenticated migration/rotation procedure. A replacement provider or disaster-recovery region cannot create a fresh stream from local journal state alone.

### 4.2 Global serialization invariants

Within one stream:
- sequence reservation key is unique on (stream_id, journal_id, sequence);
- reservation_id is unique within stream_id;
- event_id is unique within stream_id;
- one unresolved reservation maximum across all databases, clients, processes and provider failover regions;
- compare-and-append is linearizable for the stream's global head;
- every reservation is exactly prior_head + 1 and binds prior_head hash;
- all aliases for the same enrolled inventory resolve to the same stream identity and monotonic head;
- provider failover cannot create a second writable head or accept writes from a stale replica;
- loss, reset, fork, stale restore or ambiguous head causes FAILED_CLOSED, not automatic stream re-enrollment.

The witness must enforce these constraints server-side, not rely solely on the local rank-4 lock. The local lock protects one service process environment; it cannot establish global serialization across hosts or failover domains.

### 4.3 Reservation resolution invariant

The specification must define one explicit reservation state machine. Recommended states:
`ABSENT -> RESERVED -> LOCAL_CONFIRMED -> PUBLICATION_VERIFIED -> FINALIZED`.

Restoration is a branch of the same reservation, not a second reservation:
`RESERVED -> RESTORE_DETECTED -> RESTORE_STARTED -> [RESTORE_RESUMED]* -> RESTORE_COMPLETED -> PUBLICATION_VERIFIED -> FINALIZED`.

Only a cryptographically authenticated and fully verified transition may advance the state. A missing response is ambiguous; read back the same stream and idempotency key. No later sequence may be reserved while the current reservation is unresolved. The precise state that releases the one-outstanding-reservation gate must be aligned with manifest/anchor publication and Tx2; do not release it merely because local bytes exist if the publication protocol is incomplete.

## 5. Acceptance evidence to add after separate implementation authorization

For AR-07:
- crash after every possible byte offset during restoration; restart must either append only the exact missing suffix (Option A) or remain FAILED_CLOSED under explicitly selected Option B;
- prove existing partial bytes are never modified;
- mismatch at each byte position fails closed;
- concurrent writer attempt is blocked/rejected;
- fsync/readback failure cannot emit RESTORE_COMPLETED;
- repeated restarts preserve sequence and reservation identity.

For AR-08:
- duplicate event retry with same bytes returns same event;
- same event ID with altered payload fails closed;
- crash between every event transition and retry by a new process is deterministic;
- competing restoration attempts cannot both become active;
- duplicate/conflicting completion is rejected.

For AR-09:
- concurrent writers across service processes/hosts/provider regions cannot reserve competing next sequence;
- stale failover replica cannot accept writes;
- stream alias or replacement enrollment is rejected;
- restore of stale provider backup cannot roll back stream head;
- changed inventory/genesis requires authenticated migration;
- provider disaster recovery preserves stream identity and complete immutable history.

These are future acceptance requirements, not executed tests.

## 6. Decisions explicitly required from the owner

Only the following decision changes the current approved architecture direction:

**OD-08 — Partial-frame restoration policy**
- Option A: approve narrowly proof-bound exact-suffix continuation for a partial final frame belonging to the one already-reserved next sequence; arbitrary partial tails remain forbidden.
- Option B: retain v1.2 strict frame-boundary rule; partial restoration writes require separate authenticated operator recovery, and automatic crash-idempotence is not claimed.

AR-08 and AR-09 are intended to formalize the existing approved requirements (immutable/idempotent witness events and one global outstanding reservation) rather than alter the product's safety posture. If the owner sees the proposed event resolution point or stream enrollment model as a material architecture change, it must be approved separately before incorporation.

## 7. Preserved decisions and blockers

Preserved without modification:
- D1–D5.
- OD-01 through OD-07.
- Per-issuer/per-database nonce scope.
- Witness is not a Tx1 commit oracle or broker-origin authenticator.
- One unresolved global reservation; rank-4 serialization; no batching or pipelining.
- Startup-only recovery, SHADOW_SIM ONLY and all existing safety restrictions.

Still open:
- AR-01 CRITICAL and AR-06 HIGH.
- B-17 witness provider identity, administrative/storage independence, key custody, enrollment/rotation/revocation and anti-rollback qualification.
- Operator recovery authority outside any explicitly permitted exact-suffix restoration.
- Archive/checkpoint/retention semantics.
- Target filesystem and SQLite durability qualification.
- Frozen schema/canonical encoding and hash allowlist compatibility.
- Lock/singleton/request-gate implementation proof.
- Independent dynamic crash/corruption/concurrency/provider failover and clean-checkout evidence after separate implementation authorization.

**B-17: BLOCKED. B-18: BLOCKED. G1: BLOCKED. SHADOW_SIM ONLY. Implementation NOT READY.**

## 8. Non-authorization statement

This proposal is not a normative v1.3 specification and does not modify v1.2. It does not authorize source implementation, tests/code changes, schema migrations, provider integration, deployment, Phase B, Phase 2.3, DEMO, live execution, broker/MT5/XM connectivity, VPS/SSH/Wine/systemd changes, or modifications to PR #1 / PR #3. A separate explicit authorization is required for implementation.
