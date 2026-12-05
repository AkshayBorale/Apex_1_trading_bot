# B-18 v1.3 — Delegated Architecture Decision Record

**Date:** 2026-12-05  
**Basis:** The architecture owner explicitly instructed the assistant to take the outstanding OD-08 policy decision after being presented Options A and B.  
**Specification base:** v1.2 commit `b30037b895cb07697e137c98d94c7a772199834a`  
**Scope:** Architecture policy choice and documentation only. No implementation authority.

## OD-08 — Partial-frame restoration policy

**Selected: Option A — proof-bound exact-suffix continuation.**

The user delegated the decision to the assistant. The assistant selected Option A because it closes the specific self-created recovery dead-end identified by AR-07 while retaining a strict, verifiable boundary: continuation is permitted only when every existing partial byte exactly matches the leading bytes of the one already-reserved, authenticated next frame, and all witness, DB, receipt, chain, stream, offset and serialization checks pass.

This selection does NOT authorize arbitrary torn-tail repair. It does not permit truncation, overwrite, normalization, new reservations, sequence reuse, baseline reset, or recovery when any proof is missing or ambiguous. All mismatched or otherwise unexplained partial tails remain FAILED_CLOSED.

## Related AR-08 and AR-09 formalization

The v1.3 specification also formalizes:
- deterministic immutable restoration event identity and idempotent retry semantics;
- linked recovery attempts and one active restoration attempt per reservation;
- one immutable witness stream for the complete enrolled DB inventory and its global journal;
- deployment-wide single unresolved reservation across clients, hosts, processes and provider failover regions;
- release of the reservation gate only after verified journal restoration/append, manifest/anchor publication and Tx2 finalization.

These clauses formalize the already approved one-global-reservation and immutable-witness-event directions. Exact canonical event encoding, provider semantics and operational enforcement remain implementation prerequisites.

## Preserved owner decisions

D1–D5 and OD-01 through OD-07 remain unchanged, including:
- irrevocable sequence consumption at durable witness reservation;
- witness as sequence/frame durability authority, not Tx1 commit oracle or broker-origin authenticator;
- per-issuer/per-database nonce scope;
- one unresolved global reservation, rank-4 serialization and no batching/pipelining;
- exact-byte restoration with fresh Tx1/DB verification;
- SHADOW_SIM ONLY.

## Explicit non-authorization

This delegated decision and the v1.3 amendment do not approve a witness vendor/provider, production trust roots, B-17 closure, implementation, source changes, tests/code changes, schema migrations, provider integration, deployment, Phase B, Phase 2.3, DEMO, live execution, broker/MT5/XM connectivity, VPS/SSH/Wine/systemd changes, or modifications to PR #1 / PR #3.

AR-01 remains OPEN / CRITICAL. AR-06 remains OPEN / HIGH. B-17, B-18 and G1 remain BLOCKED. Implementation readiness remains NOT READY. A fresh adversarial review of the exact v1.3 commit and all remaining prerequisite evidence are required.
