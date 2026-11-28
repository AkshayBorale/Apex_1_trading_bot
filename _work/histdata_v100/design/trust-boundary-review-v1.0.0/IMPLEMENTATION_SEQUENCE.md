# Trust Boundary Implementation Sequence — v1.0.0

This is a gated proposal only. No stage below authorizes application changes, an XM/MT5 connection, live/demo account access, or order routing. The owner must authorize each future implementation stage separately after independent review.

| Stage | Work | Offline possible? | Exit evidence / gate |
|---|---|---:|---|
| 0. Design review and owner decisions | Review this package; decide required origin class, threat model, supported account/symbol scope, failure/liveness policy, retention/privacy, and acceptable residual assumptions. | Yes | Dated owner decision and independent review; no implementation authorization implied. |
| 1. Offline trust-model tests | Add a separate design harness with synthetic records for identity mismatch, replay, incomplete pages, false dates, stale/future surfaces, cost mismatches, and restore rollback. Do not modify protected existing tests unless separately authorized; keep this isolated from the baseline. | Yes | Test plan and results; every fake fixture explicitly marked synthetic, no broker claims. |
| 2. Offline evidence schema/interfaces | Specify immutable `EvidenceEnvelope`, evidence classes, source identity, capture coverage, per-symbol surfaces, sequence/high-water, status taxonomy, content hash and decision reference. Threat-model mutation/replay/serialization. | Yes | Versioned schemas, canonicalization rules, compatibility/security review. No source adapter. |
| 3. Local collector prototype with synthetic source | Build a separate-process prototype reading a deterministic fake provider; implement local authenticated IPC, OS peer checks, collector sequence, process identity, restart and local ACL experiments. No MT5 libraries, terminal or network. | Yes | Security test report explicitly limited to synthetic local process; no claim about XM/MT5 or broker origin. |
| 4. Independent security review | Review IPC, service identities, filesystem/key custody, sequence/high-water rollback, HMAC scope, audit anchoring, SQLite transaction/recovery, secrets, threat model and failure injection. | Yes | Independent findings and owner disposition. Target-host evidence may still be outstanding. |
| 5. Broker interface feasibility review | Collect authoritative written interface descriptions for the exact supported terminal/broker version/account; resolve field access, timestamps/timezone, complete pagination/history, IDs, conversion/costs, account switching, read-only limits and any signed-source support. | No terminal probe needed for documentary review; direct capability verification needs a separately approved bounded diagnostic. | Cited authoritative materials and unresolved list. Current task does not authorize a connection; Phase 2.3 stays blocked. |
| 6. Separate future integration authorization | Only after owner/reviewer decisions and all prerequisite blockers: plan a strictly read-only, isolated, refuse-first adapter and bounded diagnostic, with no order-capable API. | No | Explicit written project-owner authorization and fresh safety review. Not authorized by this document. |
| 7. Later operational/release decision | Independently decide whether evidence supports the intended guarantee, perform target-host/backup/restore and operational tests, and authorize each next phase. | No | Separate written release decision. No execution path is proposed or enabled here. |

## Ordering constraints

- Stages 1–4 can proceed without connecting to XM/MT5, using only synthetic fixtures and a separate design branch/directory.
- Stage 5 must not be silently converted into a diagnostic connection; any live interface inspection is a future, separately authorized task.
- The desired broker-origin assurance is not satisfied by Stage 3. If Stage 5 finds no broker signature protocol, the owner must either accept a clearly weaker trusted-local-process model for a narrowly defined purpose or retain fail-closed operation.
- Do not enable order execution at any stage in this sequence. Magic Number 1001 and APEX Magic Number 2002 remain unchanged.
