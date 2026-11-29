# Security limitations

This is a synthetic offline interface. Ed25519 recovery permits demonstrate signature mechanics but do not establish production operator identity, trusted hardware, process integrity, production key custody, or real broker authorization. A process attacker who can replace trusted-key configuration or code can compromise local authorization.

No broker trust root, XM signing contract, authenticated local collector, production HMAC custody, or production monotonic-anchor provider exists in this package. The reference replay anchor is test-only. A Chrony/NTS host-clock adapter is implemented in code, but no production host configuration or approved NTS source allowlist has been verified or installed by this package. These constraints remain fail closed. `cryptography` is isolated to v1.0.1 requirements and was not installed or added to project-wide requirements.

## Replay persistence trust boundary (R-1 remediation)

The v1.0.1 replay store's public `consume()` method rejects direct persistence. Accepted evidence is persisted by the validated ingestion pipeline only as an API design convention. The private `ReplayStore._persist_validated()` method is not a security boundary: Python code already executing in the same process can call private methods or alter module state. This package therefore trusts all in-process code and dependencies. Do not expose the replay store to untrusted plugins, extensions, dynamically loaded code, or callers sharing the process. If that threat model is required, move validation and persistence behind a separate OS process/service with a narrow authenticated IPC interface; Python naming conventions cannot provide privilege separation.

The synthetic offline package has no production-facing ingestion integration. This change does not authorize broker connectivity, MT5/XM access, live execution, or Phase 2.3.


## F-7 trusted-clock boundary — code mitigation and deployment gate

The public `validate_evidence()` and `validate_and_consume_evidence()` APIs no longer accept a caller-supplied `now` value or clock provider. They obtain one immutable sample from a process-installed clock authority. The same sample is used for freshness, sequence validation, result metadata, and the persisted replay validation timestamp. Recovery-permit expiry checks also obtain time from the installed authority; `RecoveryAuthorizationContext` no longer carries a caller-supplied validation time.

The host adapter, `ChronyNTSClock`, reads `tracking`, `sources`, and `authdata` from the local Chrony command interface at `127.0.0.1`. It requires an explicit source allowlist, NTS authentication state, recent reachability, bounded stratum/offset/dispersion/uncertainty, and agreement between wall-clock and monotonic progression. Clock faults latch until an explicit healthy recovery call. Missing or unhealthy authority returns `CLOCK_UNTRUSTED` before replay state is read or mutated. Tests assert unchanged ledger digest, checkpoint, and external anchor. Clock source ID, sample ID, and uncertainty are returned in `ValidationResult`; they are not yet durably stored as columns in the replay ledger. Independent review must decide whether durable source/sample provenance is required before deployment.

The trusted host bootstrap requires `APEX_TRUSTED_NTS_SOURCES` and must be called before validation/recovery APIs. There is no default allowlist. The actual Oracle VPS Chrony configuration, NTS source list, and loopback `opencommands authdata` permission have not been inspected or changed. The package has no production ingestion/service bootstrap integration. Therefore the caller-clock injection path is blocked at the code API, but production deployment acceptance remains **PENDING**.

The package trusts code executing inside its own process. Python private helpers and module state are not a privilege boundary; do not load untrusted plugins or dynamic code into this process. If hostile same-process code is in scope, isolate validation and persistence behind a separate OS process and authenticated IPC.

F-7 must not be marked production-accepted until the actual host checks, approved allowlist, service bootstrap integration, and independent security review are complete. G1 remains blocked; Phase 2.3 is not authorized; execution remains synthetic/offline and SHADOW_SIM-only.
