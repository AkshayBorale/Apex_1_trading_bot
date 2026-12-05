# B-5 / S-5 Remediation Report

## Summary

Removed caller-controlled authorization of `submitted`/`open` reservation release on the production path. Production now fails closed. SHADOW_SIM synthetic path retained with replay protection.

## Changed files

- `app/db.py`: `release_reservation_after_reconciliation`, `reconcile_on_restart`, schema v9 migration, `BrokerPositionSnapshot`, `verify_broker_position_snapshot`.
- `tests/test_v040_remediation_regressions.py`: production release expectation updated to fail-closed.

## Security properties

1. Arbitrary strings/UUIDs/references/booleans/hashes/caller assertions never release in production.
2. Internal naming is not an authorization boundary; checks bind to persistent DB role.
3. Caller-supplied hashes not accepted as proof (production blocked).
4. Production verifier fails closed (G1).
5. Replay protection ledger added.
6. Missing/stale/malformed evidence retains reservation.
7. Atomic transaction + integrity publication preserved.
8. Concurrent attempts serialized; duplicate release prevented.
9. SHADOW_SIM lifecycle preserved (synthetic, not broker-authenticated).
10. No silent downgrade of open/submitted reservations.

G1 remains BLOCKED. No broker connectivity implemented.
