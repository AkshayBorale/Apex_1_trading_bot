# Security limitations and fail-closed boundaries

This is an offline interface prototype. No evidence is trusted for broker-origin decisions or trading.

1. **No broker trust root or signature contract.** Class A Ed25519 code exercises verification mechanics only when a trusted key is explicitly injected. No XM key, certificate source, rotation or revocation service is defined. Class A without an available valid key fails closed. A synthetic test key is never an XM credential.
2. **No authenticated local collector.** Class B requires a registered synthetic collector. The package has no hardened process, OS identity/IPC attestation, binary release chain, or collector deployment. A collector name alone is not proof.
3. **No production HMAC key custody.** Class C implements HMAC-SHA256 mechanics, key IDs, status and constant-time checks. The only accepted key origin is synthetic test material. A local HMAC cannot establish broker origin.
4. **No production monotonic anchor.** Replay state requires an independently durable monotonic anchor outside the SQLite/checkpoint rollback domain. Only an interface and in-memory test double exist. Production replay acceptance is unavailable until a reviewed provider with atomic generation compare-and-swap, custody, backup and recovery semantics is supplied.
5. **Synthetic initialization only.** Store bootstrap is explicitly named and scoped to synthetic tests. A lost database, checkpoint or anchor is a recovery condition; there is no reset or auto-recovery path.
6. **Python dependency not declared.** The runtime uses `cryptography`; it was present during implementation but the existing requirements are intentionally untouched. Reproducible installation from repository requirements is not established.
7. **Test scope is finite.** Deterministic generated property cases are used because Hypothesis is not an existing dependency. Mutation experiments and independent third-party review are not claimed unless separately recorded in reports.
8. **Consumer enforcement not integrated.** Validation interfaces are not wired into the trading engine. No strategy or risk decision may infer authorization from this package.

These limitations mean there are no claims of production readiness, real broker authentication, execution readiness, or live safety. Remediation requires a separately authorized design and independent review; this stage does not proceed to that work.
