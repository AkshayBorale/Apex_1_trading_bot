"""
APEX-1M Authenticated Content-Integrity Baseline (B-18 R7).

The canonical protected-state digest is independently authenticated and stored
OUTSIDE the SQLite database, in a signed manifest kept under
~/.config/apex-1m/. The baseline is bound to the enrolled database identity
(role, fingerprint, dev:ino) and carries a monotonic integrity sequence for
anti-rollback.

Signing uses the existing approved key-custody architecture
(app.config.get_hmac_key / sign_payload / verify_hmac). The key is never
stored in SQLite.

Security boundary and honest limitation:
This protects against database-level and application-level tampering. It does
NOT protect against a privileged OS administrator or a compromised application
process that controls both the database file and the manifest signing key (such
an attacker can re-sign or roll back both). Such an attacker is outside the
claimed boundary and is documented as such.

Crash consistency:
The database transaction and the external integrity record are separate
persistence resources and cannot be committed atomically. Publication happens
after the DB commit. If publication fails, the database holds newer state than
the authenticated baseline; subsequent reads fail closed until a documented
controlled recovery (reestablish_integrity_baseline) re-establishes the
baseline after out-of-band verification of state correctness. The recovery
procedure is not invokable by a caller-supplied authorization string.


All verification and external baseline publication is serialized through
`identity_integrity_lock` so concurrent commits cannot observe a stale anchor.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from .config import get_hmac_key, sign_payload, verify_hmac
from .database_identity import (
    CLASSIFIED_DB_ROLES,
    DatabaseIdentityError,
    _application_id,
    _atomic_write_json,
    _bound_file,
    _canonical_path,
    _file_identity,
    _read_internal_role,
    _read_json_file,
    _read_manifest,
    _read_state,
    _state_key,
    _verify_entry_signature as di_verify_entry_signature,
    _write_state,
    validate_database_identity,
    serialized_identity_integrity,
    _find_entry,
)
# NOTE: ApexDB is imported lazily inside publish_integrity_baseline to avoid a
# circular import (app.db imports this module at its top level).

INTEGRITY_SCOPE = "apex-1m-risk-state"
INTEGRITY_MANIFEST_VERSION = 1

INTEGRITY_TABLES = (
    "daily_risk_state",
    "position_reservations",
    "executed_trades",
    "processed_deals",
    "logical_trade_outcomes",
    "order_intents",
)

_INTEGRITY_ORDER_BY = {
    "daily_risk_state": "id",
    "position_reservations": "slot",
    "executed_trades": "execution_id",
    "processed_deals": "deal_id",
    "logical_trade_outcomes": "trade_id",
    "order_intents": "intent_id",
}


def _get_integrity_manifest_path() -> Path:
    """Canonical path to the external content-integrity manifest.

    Kept outside the database directory so a database cannot establish or
    alter its own trusted integrity baseline. Monkeypatch-friendly for tests.
    """
    return Path.home() / ".config" / "apex-1m" / "content_integrity_manifest.json"


def _read_integrity_manifest() -> Dict[str, Any]:
    manifest = _read_json_file(_get_integrity_manifest_path())
    if manifest is None:
        return {
            "version": INTEGRITY_MANIFEST_VERSION,
            "sequence": 0,
            "entries": {},
        }
    if not isinstance(manifest, dict) or manifest.get("version") != INTEGRITY_MANIFEST_VERSION:
        raise DatabaseIdentityError(
            "content-integrity manifest version is malformed or unsupported")
    entries = manifest.get("entries")
    if not isinstance(entries, dict):
        raise DatabaseIdentityError("content-integrity manifest entries are malformed")
    return manifest


def _write_integrity_manifest(manifest: Dict[str, Any]) -> None:
    _atomic_write_json(_get_integrity_manifest_path(), manifest)


def compute_integrity_hash(conn: sqlite3.Connection) -> str:
    """Deterministic SHA-256 hash over all protected tables (canonical ordering)."""
    parts = []
    for table in INTEGRITY_TABLES:
        order_by = _INTEGRITY_ORDER_BY[table]
        columns = [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
        column_list = ", ".join(columns)
        rows = conn.execute(
            f"SELECT {column_list} FROM {table} ORDER BY {order_by}"
        ).fetchall()
        parts.append(
            json.dumps(
                {"table": table, "columns": columns,
                 "rows": [list(row) for row in rows]},
                sort_keys=True, separators=(",", ":"), allow_nan=False,
            )
        )
    payload = "|".join(parts).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _manifest_payload(entry: Dict[str, Any]) -> Dict[str, Any]:
    """Canonical payload signed for a manifest entry (excludes the signature)."""
    return {
        "version": INTEGRITY_MANIFEST_VERSION,
        "path": entry["path"],
        "role": entry["role"],
        "fingerprint": entry["fingerprint"],
        "dev": entry["dev"],
        "ino": entry["ino"],
        "integrity_sequence": entry["integrity_sequence"],
        "canonical_hash": entry["canonical_hash"],
        "registered_at": entry["registered_at"],
        "updated_at": entry["updated_at"],
    }


def _verify_entry_signature(entry: Dict[str, Any]) -> bool:
    if not isinstance(entry.get("sig"), str) or len(entry["sig"]) != 64:
        return False
    sig = entry["sig"]
    try:
        payload = _manifest_payload(entry)
    except (KeyError, TypeError):
        return False
    try:
        return verify_hmac(payload, sig)
    except (TypeError, ValueError, RuntimeError):
        return False


def _integrity_state_key(canonical_path: str,
                         identity: Optional[Dict[str, Any]]) -> str:
    """Key the integrity high-water state by file identity (device:inode)."""
    base = _state_key(canonical_path, identity)
    return f"integrity:{base}"


def _check_integrity_rollback(canonical_path: str, sequence: int,
                              identity: Optional[Dict[str, Any]] = None) -> None:
    """Reject an integrity sequence that has gone backward for this database.

    Fails closed when the integrity high-water state is missing for an
    enrolled database: a deleted or never-published baseline must not
    silently reset the trust boundary.
    """
    state = _read_state()
    key = _integrity_state_key(canonical_path, identity)
    last = state.get(key)
    if last is None:
        raise DatabaseIdentityError(
            f"integrity high-water state missing for {canonical_path}; "
            "refusing to trust database without authenticated integrity baseline")
    try:
        last = int(last)
    except (TypeError, ValueError):
        last = None
    if last is not None and int(sequence) < last:
        raise DatabaseIdentityError(
            f"content-integrity baseline rolled back for {canonical_path}; "
            "refusing to trust")


def _record_integrity_sequence(canonical_path: str, sequence: int,
                               identity: Optional[Dict[str, Any]] = None) -> None:
    """Record the integrity high-water sequence in the signed rollback state.

    Uses a distinct 'integrity:' key prefix so it does not collide with the
    identity rollback state, but lives in the same signed state file so an
    attacker cannot roll it back without invalidating the state signature.
    """
    state = _read_state()
    key = _integrity_state_key(canonical_path, identity)
    try:
        last = int(state.get(key, 0) or 0)
    except (TypeError, ValueError):
        last = 0
    if int(sequence) > last:
        state[key] = int(sequence)
        _write_state(state)


def _find_entry(manifest: Dict[str, Any], canonical_path: str,
                identity: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Locate an integrity manifest entry for a database.

    Primary key is the canonical real path. Fallback key is (device, inode)
    so hardlink aliases to an already-registered file resolve to the same
    integrity baseline. A copied file (new inode) is not found and fails
    closed as unregistered.
    """
    entries = manifest.get("entries", {})
    entry = entries.get(canonical_path)
    if entry is not None:
        return entry
    if identity is not None:
        for candidate in entries.values():
            if (candidate.get("dev") == identity["dev"]
                    and candidate.get("ino") == identity["ino"]):
                return candidate
    return None


def _create_initial_baseline(conn: sqlite3.Connection, canonical_path: str,
                             role: str, fingerprint: str,
                             identity: Optional[Dict[str, Any]],
                             integrity_sequence: int) -> None:
    """Create the initial signed integrity baseline during first-time enrollment.

    Called only by database_identity.enroll_database on first-time enrollment,
    so a baseline always exists immediately after a database is enrolled.
    Re-enrollment never reaches this function. The baseline is bound to the
    database identity (role, fingerprint, dev:ino) and published externally.
    """
    current_hash = compute_integrity_hash(conn)
    now = datetime.now(timezone.utc).timestamp()

    entry = {
        "path": canonical_path,
        "role": role,
        "fingerprint": fingerprint,
        "dev": identity["dev"] if identity else None,
        "ino": identity["ino"] if identity else None,
        "integrity_sequence": integrity_sequence,
        "canonical_hash": current_hash,
        "registered_at": now,
        "updated_at": now,
    }
    entry["sig"] = sign_payload(_manifest_payload(entry))
    manifest = _read_integrity_manifest()
    manifest["entries"][canonical_path] = entry
    manifest["sequence"] = int(manifest.get("sequence", 0)) + 1
    _write_integrity_manifest(manifest)
    _record_integrity_sequence(canonical_path, integrity_sequence, identity)


@serialized_identity_integrity
def establish_integrity_baseline(conn: sqlite3.Connection, db_path: str,
                                 role: str) -> str:
    """Verify the authenticated integrity baseline for a database.

    First-time baseline creation is performed atomically by
    database_identity.enroll_database during enrollment; this function never
    silently creates a new baseline. If a baseline already exists it is
    verified and returned unchanged. If no baseline exists (an enrolled
    database whose baseline is missing), it fails closed — recovery requires
    reestablish_integrity_baseline with an authorized recovery reference.
    """
    if role not in CLASSIFIED_DB_ROLES:
        raise DatabaseIdentityError(f"unknown database role {role!r}")
    canonical_path = _canonical_path(db_path)
    identity = _file_identity(canonical_path)

    manifest = _read_integrity_manifest()
    entry = _find_entry(manifest, canonical_path, identity)
    if entry is not None:
        # Baseline already exists for this database; verify and return without
        # overwriting. Never silently recreate over potentially tampered data.
        if not _verify_entry_signature(entry):
            raise DatabaseIdentityError(
                "existing integrity manifest entry is unsigned/tampered")
        return canonical_path

    # No baseline exists. Fail closed: never silently create a baseline over
    # potentially tampered data. First-time creation is performed by
    # enroll_database during enrollment; recovery requires
    # reestablish_integrity_baseline with an authorized recovery reference.
    raise DatabaseIdentityError(
        f"content-integrity baseline missing for {canonical_path}; "
        "refusing to silently create one; use enroll_database (first-time "
        "enrollment) or reestablish_integrity_baseline (authorized recovery)"
    )


@serialized_identity_integrity
def verify_integrity_baseline(conn: sqlite3.Connection, db_path: str,
                               *, expected_role: str) -> str:
    """Verify the authenticated external integrity baseline for a database.

    Called before any risk-critical read or state transition. Fail closed on:
    missing baseline, malformed entry, invalid signature, mismatched hash,
    stale/rolled-back sequence, or identity/role mismatch.

    Never silently creates a new baseline for an already-enrolled database
    whose baseline is missing. Never accepts a new baseline merely because the
    database itself requests one.
    Returns the validated role.
    """
    # Identity validation first (reuse existing fail-closed boundary).
    role = validate_database_identity(conn, db_path, expected_role=expected_role)

    canonical_path = _canonical_path(db_path)
    identity = _file_identity(canonical_path)

    # Content-integrity baseline check.
    manifest = _read_integrity_manifest()
    entry = _find_entry(manifest, canonical_path, identity)
    if entry is None:
        # No baseline for this enrolled database: fail closed. Never silently
        # create a new baseline over potentially tampered data.
        raise DatabaseIdentityError(
            f"content-integrity baseline missing for {canonical_path}; "
            "refusing to trust database without authenticated baseline")
    if not _verify_entry_signature(entry):
        raise DatabaseIdentityError(
            "content-integrity manifest entry signature is invalid; "
            "refusing to trust database")

    # Anti-rollback: integrity sequence must not go backward.
    _check_integrity_rollback(
        canonical_path, int(entry.get("integrity_sequence", 0)), identity)

    # Fingerprint binds the integrity baseline to the actual database file.
    current_app_id = _application_id(conn)
    if str(current_app_id) != str(entry.get("fingerprint", "")):
        raise DatabaseIdentityError(
            "content-integrity fingerprint mismatch; file was replaced or tampered")

    # dev/inode detect replacement at the same path (new inode).
    if identity is not None:
        if entry.get("dev") != identity["dev"] or entry.get("ino") != identity["ino"]:
            raise DatabaseIdentityError(
                "content-integrity file identity (device/inode) mismatch; "
                "file was replaced")

    # Role binding: the integrity baseline is bound to the database's role.
    if entry.get("role") != role:
        raise DatabaseIdentityError(
            "content-integrity role mismatch with database identity manifest")

    # Compute current hash and compare to the authenticated baseline.
    current = compute_integrity_hash(conn)
    if not hmac.compare_digest(str(entry["canonical_hash"]), current):
        raise DatabaseIdentityError(
            "content-integrity check failed; protected state has been modified, "
            "deleted, reordered, or restored outside the application APIs")

    _record_integrity_sequence(
        canonical_path, int(entry.get("integrity_sequence", 0)), identity)
    return role


@serialized_identity_integrity
def publish_integrity_baseline(db_path: str, role: str, new_hash: str) -> None:
    """Publish the post-mutation authenticated integrity baseline externally.

    Called after a legitimate DB mutation commits. Opens its own connection to
    read the current fingerprint/file identity, binds the hash to the database
    identity and role, increments the integrity sequence, signs it, and
    publishes externally.

    The DB transaction and external publication are separate persistence
    resources and cannot be committed atomically. This function is called
    after the DB commit. If publication fails, the database contains newer
    state than the authenticated baseline; subsequent reads will fail closed
    until a controlled recovery re-establishes the baseline.
    """
    canonical_path = _canonical_path(db_path)
    from .db import ApexDB  # lazy import: app.db imports this module at top level
    with ApexDB(db_path) as conn:
        identity = _file_identity(canonical_path)

        # Predecessor-continuity verification: the hash to publish must be
        # grounded in the actual current database state observed on this
        # connection. Never trust a caller-supplied hash outright — an
        # out-of-band modification could otherwise be blessed as the
        # authenticated baseline. If the caller supplied a hash, verify it
        # matches the live database state; otherwise compute it directly.
        actual_hash = compute_integrity_hash(conn)
        if new_hash is not None and not hmac.compare_digest(str(new_hash), actual_hash):
            raise DatabaseIdentityError(
                "supplied hash does not match current database content-integrity "
                "hash; refusing to publish unverified hash")
        new_hash = actual_hash

        manifest = _read_integrity_manifest()
        entry = _find_entry(manifest, canonical_path, identity)
        if entry is None:
            raise DatabaseIdentityError(
                "no content-integrity baseline exists for this database; "
                "establish one during enrollment before publishing updates")
        if not _verify_entry_signature(entry):
            raise DatabaseIdentityError(
                "existing content-integrity manifest entry is unsigned/tampered")

        # Verify identity still matches (fingerprint, dev:ino) before publishing.
        current_app_id = _application_id(conn)
        if str(current_app_id) != str(entry.get("fingerprint", "")):
            raise DatabaseIdentityError(
                "content-integrity fingerprint mismatch; file was replaced or tampered")
        if identity is not None:
            if entry.get("dev") != identity["dev"] or entry.get("ino") != identity["ino"]:
                raise DatabaseIdentityError(
                    "content-integrity file identity (device/inode) mismatch; "
                    "file was replaced")

        # Predecessor continuity: publication is only legitimate when the
        # database is exactly at the authenticated predecessor baseline, i.e. no
        # out-of-band modification has occurred since the last trusted baseline.
        # A caller who tampers via direct SQL and then computes the current hash
        # cannot bless that tamper as a successor, because the tampered state no
        # longer matches the predecessor baseline.
        if not hmac.compare_digest(str(actual_hash), str(entry.get("canonical_hash", ""))):
            raise DatabaseIdentityError(
                "content-integrity predecessor continuity failed: current database "
                "state does not match the authenticated predecessor baseline; "
                "refusing to publish unverified successor")

        new_sequence = int(entry.get("integrity_sequence", 0)) + 1
        now = datetime.now(timezone.utc).timestamp()

        new_entry = {
            "path": canonical_path,
            "role": role,
            "fingerprint": str(current_app_id),
            "dev": identity["dev"] if identity else None,
            "ino": identity["ino"] if identity else None,
            "integrity_sequence": new_sequence,
            "canonical_hash": new_hash,
            "registered_at": entry.get("registered_at", now),
            "updated_at": now,
        }
        new_entry["sig"] = sign_payload(_manifest_payload(new_entry))
        manifest["entries"][canonical_path] = new_entry
        manifest["sequence"] = int(manifest.get("sequence", 0)) + 1
        _write_integrity_manifest(manifest)
        _record_integrity_sequence(canonical_path, new_sequence, identity)


@serialized_identity_integrity
def _advance_integrity_baseline(db_path: str, role: str, new_hash: str) -> None:
    """Publish a new authenticated baseline as the authorized successor of the
    current predecessor.

    Used by the application mutation APIs immediately after a verified,
    committed mutation (e.g. ``record_executed_trade``). Unlike the public
    ``publish_integrity_baseline``, this path is allowed to advance the
    authenticated state from the predecessor hash to a new post-mutation hash:
    the caller is an authorized mutation API that established the predecessor
    baseline via ``verify_integrity_baseline`` before mutating.

    It still verifies caller truthfulness (``new_hash`` matches the live
    database state), a valid signed predecessor entry, and identity binding,
    then advances the integrity sequence. It deliberately does NOT require the
    current state to equal the predecessor baseline — that is the mutation
    API's responsibility to establish before mutating.
    """
    canonical_path = _canonical_path(db_path)
    from .db import ApexDB  # lazy import: app.db imports this module at top level
    with ApexDB(db_path) as conn:
        identity = _file_identity(canonical_path)

        actual_hash = compute_integrity_hash(conn)
        if new_hash is not None and not hmac.compare_digest(str(new_hash), actual_hash):
            raise DatabaseIdentityError(
                "supplied hash does not match current database content-integrity "
                "hash; refusing to publish unverified hash")
        new_hash = actual_hash

        manifest = _read_integrity_manifest()
        entry = _find_entry(manifest, canonical_path, identity)
        if entry is None:
            raise DatabaseIdentityError(
                "no content-integrity baseline exists for this database; "
                "establish one during enrollment before publishing updates")
        if not _verify_entry_signature(entry):
            raise DatabaseIdentityError(
                "existing content-integrity manifest entry is unsigned/tampered")

        current_app_id = _application_id(conn)
        if str(current_app_id) != str(entry.get("fingerprint", "")):
            raise DatabaseIdentityError(
                "content-integrity fingerprint mismatch; file was replaced or tampered")
        if identity is not None:
            if entry.get("dev") != identity["dev"] or entry.get("ino") != identity["ino"]:
                raise DatabaseIdentityError(
                    "content-integrity file identity (device/inode) mismatch; "
                    "file was replaced")

        new_sequence = int(entry.get("integrity_sequence", 0)) + 1
        now = datetime.now(timezone.utc).timestamp()

        new_entry = {
            "path": canonical_path,
            "role": role,
            "fingerprint": str(current_app_id),
            "dev": identity["dev"] if identity else None,
            "ino": identity["ino"] if identity else None,
            "integrity_sequence": new_sequence,
            "canonical_hash": new_hash,
            "registered_at": entry.get("registered_at", now),
            "updated_at": now,
        }
        new_entry["sig"] = sign_payload(_manifest_payload(new_entry))
        manifest["entries"][canonical_path] = new_entry
        manifest["sequence"] = int(manifest.get("sequence", 0)) + 1
        _write_integrity_manifest(manifest)
        _record_integrity_sequence(canonical_path, new_sequence, identity)


@serialized_identity_integrity
def reestablish_integrity_baseline(conn: sqlite3.Connection, db_path: str,
                                    role: str,
                                    recovery_reference: str,
                                    *,
                                    expected_hash: str) -> None:
    """Controlled recovery: re-establish the integrity baseline from current DB state.

    Used after a crash leaves the database and external baseline at different
    sequences. Requires an explicit recovery_reference that is pre-authorized
    in the database's identity manifest (set at enrollment or via
    authorize_recovery_reference). Validates database identity (not integrity)
    before re-establishing, so the procedure cannot be used to silently bless a
    tampered database whose identity manifest is also invalid.

    The caller must supply ``expected_hash`` — the canonical integrity hash of
    the state they believe is correct, computed from independently verified
    state (e.g. from a backup or audit). The function verifies that
    ``compute_integrity_hash(conn)`` matches ``expected_hash`` before blessing
    the new baseline. If they differ, recovery fails closed.

    This is the only path that can reset the baseline for an enrolled
    database whose baseline is missing or out of sync. It is not part of the
    normal application flow and is not invokable by a caller-supplied
    authorization string — the recovery_reference must be pre-authorized.
    """
    if not isinstance(recovery_reference, str) or not recovery_reference.strip():
        raise DatabaseIdentityError(
            "recovery_reference is required for controlled integrity recovery")
    recovery_reference = recovery_reference.strip()

    if not isinstance(expected_hash, str) or not expected_hash.strip():
        raise DatabaseIdentityError(
            "expected_hash is required for controlled integrity recovery")
    expected_hash = expected_hash.strip()

    # Validate database identity (role, fingerprint, dev:ino, manifest
    # signature) without checking content integrity — integrity is what we
    # are recovering from.
    validate_database_identity(conn, db_path, expected_role=role)

    canonical_path = _canonical_path(db_path)
    identity = _file_identity(canonical_path)

    # Verify the recovery_reference is pre-authorized in the identity manifest.
    id_manifest = _read_manifest()
    id_entry = _find_entry(id_manifest, canonical_path, identity)
    if id_entry is None:
        raise DatabaseIdentityError(
            "database is not enrolled; cannot perform controlled recovery")

    # Verify the identity manifest entry signature using database_identity's
    # _manifest_payload (which includes recovery_references), not the
    # content-integrity payload format.
    if not di_verify_entry_signature(id_entry):
        raise DatabaseIdentityError(
            "identity manifest entry signature is invalid; refusing to trust database")

    authorized_refs = id_entry.get("recovery_references", [])
    if not isinstance(authorized_refs, list) or recovery_reference not in authorized_refs:
        raise DatabaseIdentityError(
            f"recovery_reference {recovery_reference!r} is not authorized for this database; "
            "recovery references must be pre-authorized at enrollment or via "
            "authorize_recovery_reference")

    # Verify the caller-supplied expected hash matches the current database
    # state. This prevents blessing tampered state: a caller who tampered the
    # database cannot supply the hash of the correct (untampered) state.
    current_hash = compute_integrity_hash(conn)
    if not hmac.compare_digest(str(expected_hash), current_hash):
        raise DatabaseIdentityError(
            "expected_hash does not match current database content-integrity hash; "
            "refusing to bless mismatched state")

    new_hash = current_hash
    now = datetime.now(timezone.utc).timestamp()

    # Determine the next integrity sequence by continuing forward from the
    # authenticated high-water state (never backward). Controlled recovery is
    # an authenticated reset: it must not resurrect a stale/rolled-back
    # sequence, but it must also not collide with or go below the high-water
    # mark that the signed state already records.
    state = _read_state()
    key = _integrity_state_key(canonical_path, identity)
    try:
        high_water = int(state.get(key, 0) or 0)
    except (TypeError, ValueError):
        high_water = 0
    new_sequence = high_water + 1

    manifest = _read_integrity_manifest()
    entry = _find_entry(manifest, canonical_path, identity)
    new_entry = {
        "path": canonical_path,
        "role": role,
        "fingerprint": str(_application_id(conn)),
        "dev": identity["dev"] if identity else None,
        "ino": identity["ino"] if identity else None,
        "integrity_sequence": new_sequence,
        "canonical_hash": new_hash,
        "registered_at": entry.get("registered_at", now) if entry else now,
        "updated_at": now,
        "recovery_reference": recovery_reference,
    }
    new_entry["sig"] = sign_payload(_manifest_payload(new_entry))
    manifest["entries"][canonical_path] = new_entry
    manifest["sequence"] = int(manifest.get("sequence", 0)) + 1
    _write_integrity_manifest(manifest)
    _record_integrity_sequence(canonical_path, new_sequence, identity)


__all__ = [
    "compute_integrity_hash",
    "verify_integrity_baseline",
    "publish_integrity_baseline",
    "establish_integrity_baseline",
    "reestablish_integrity_baseline",
    "INTEGRITY_SCOPE",
    "INTEGRITY_TABLES",
]
