# Security limitations

This is a synthetic offline interface. Ed25519 recovery permits demonstrate signature mechanics but do not establish production operator identity, trusted hardware, process integrity, production key custody, or real broker authorization. A process attacker who can replace trusted-key configuration or code can compromise local authorization.

No broker trust root, XM signing contract, authenticated local collector, production HMAC custody, or production monotonic-anchor provider exists in this package. The reference anchor is test-only. These constraints remain fail closed and are outside R-01 through R-06. `cryptography` is isolated to v1.0.1 requirements and was not installed or added to project-wide requirements.

## Replay persistence trust boundary (R-1 remediation)

The v1.0.1 replay store's public `consume()` method rejects direct persistence. Accepted evidence is persisted by the validated ingestion pipeline only as an API design convention. The private `ReplayStore._persist_validated()` method is not a security boundary: Python code already executing in the same process can call private methods or alter module state. This package therefore trusts all in-process code and dependencies. Do not expose the replay store to untrusted plugins, extensions, dynamically loaded code, or callers sharing the process. If that threat model is required, move validation and persistence behind a separate OS process/service with a narrow authenticated IPC interface; Python naming conventions cannot provide privilege separation.

The synthetic offline package has no production-facing ingestion integration. This change does not authorize broker connectivity, MT5/XM access, live execution, or Phase 2.3.
