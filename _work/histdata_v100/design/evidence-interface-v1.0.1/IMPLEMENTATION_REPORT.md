# Implementation report

R-01/R-05 use `RecoveryPermit`, `TrustedRecoveryKey`, `RecoveryTrustConfiguration`, and `RecoveryAuthorizationContext`. The canonical Ed25519 signature covers permit identity, issuer, key ID, target state, scope, session, evidence reference, issue/not-before/expiry timestamps, nonce, algorithm, replay-state digest, and high-water mark. A permit is reverified at every protected transition. SQLite persists used permit IDs/nonces in the same digest/checkpoint/anchor domain; rejected attempts roll back and tests reopen the store to inspect state.

R-02 defines a synthetic exact volume contract only: string Decimal, `0 < volume <= 1000000`, max eight fractional digits. It does not infer any broker contract or volume step.

R-03 introduces consumer-supplied `BrokerDateContext`. Current-day evidence must exactly match the expected broker date. Historical data is limited to `deal_history`, an explicitly authorized account/server/surface/capture/window, and a non-current-risk consumer purpose. Envelope metadata cannot select historical mode.

R-04 removes content/payload uniqueness as a replay identity. Evidence ID, capture ID, stream sequence, timestamps, provenance, SQLite transactions, restart checks, checkpoint and anchor verification remain mandatory.

R-06 extracts the v0.1.2 release ZIP into a temporary directory with an explicit pytest base temp. The historical report is modified only in that disposable copy; original report, manifest, ZIP, and all 497 baseline paths remain unchanged.
