"""
APEX-1M Trusted Database Identity (B-18 R5).

Independent, externally protected database-role authority.

A database's role is established and validated by a signed manifest kept
outside the database file (in ~/.config/apex-1m), never by a role field
stored inside the database being classified. This makes the role binding
tamper-evident against:

  * direct SQL changes to an in-database role marker (R4 Finding B),
  * database file replacement / substitution,
  * path-alias attacks (symlink, hardlink, relative/absolute, ``..``),
  * manifest deletion, replacement, tampering, and rollback.

The signing key is managed by ``app.config.get_hmac_key()`` (POSIX
O_NOFOLLOW traversal, owner/mode verification, atomic publication) and is
never stored in the SQLite database.

Security boundary and honest limitation:
This protects against database-level and application-level tampering. It
does NOT protect against a privileged OS administrator or a compromised
application process that controls both the database file and the manifest
signing key (and can re-sign or roll back both). Such an attacker is
outside the claimed boundary and is documented as such.
"""
from __future__ import annotations

import json
import os
import random
import sqlite3
import stat
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import get_hmac_key, sign_payload, verify_hmac

DB_ROLE_PRODUCTION = "PRODUCTION"
DB_ROLE_SHADOW_SIM = "SHADOW_SIM"
CLASSIFIED_DB_ROLES = frozenset({DB_ROLE_PRODUCTION, DB_ROLE_SHADOW_SIM})

MANIFEST_VERSION = 1

# SQL shared with app.db for the internal cross-check table.
DATABASE_IDENTITY_SQL = """
CREATE TABLE IF NOT EXISTS database_identity (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    role TEXT NOT NULL CHECK (role IN ('PRODUCTION', 'SHADOW_SIM')),
    role_source TEXT NOT NULL DEFAULT 'explicit',
    initialized_at REAL NOT NULL,
    classifier TEXT NOT NULL DEFAULT ''
);
"""


class DatabaseIdentityError(ValueError):
    """Fail-closed error raised for any database identity problem."""


def _get_manifest_path() -> Path:
    """Canonical path to the external identity manifest.

    Kept outside the database directory so a database cannot establish or
    alter its own trusted identity. Monkeypatch-friendly for tests.
    """
    return Path.home() / ".config" / "apex-1m" / "database_identity_manifest.json"


def _get_state_path() -> Path:
    """Canonical path to the per-database rollback high-water state."""
    return Path.home() / ".config" / "apex-1m" / "database_identity_state.json"


_CONFIG_DIR = Path.home() / ".config" / "apex-1m"


def _config_dir_fd(create: bool = False) -> int:
    """Open ~/.config/apex-1m with O_NOFOLLOW; verify ownership and mode."""
    if os.name != "posix":
        raise DatabaseIdentityError("identity key custody requires POSIX")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
    target = _CONFIG_DIR
    if not target.is_absolute():
        raise DatabaseIdentityError("identity config directory must be absolute")
    uid = os.getuid()
    fd = os.open(target.anchor, flags)
    try:
        parts = target.parts
        for index, component in enumerate(parts[1:]):
            try:
                child = os.open(component, flags, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    raise DatabaseIdentityError(
                        f"identity config directory component missing: {component}"
                    )
                os.mkdir(component, 0o700, dir_fd=fd)
                try:
                    os.fsync(fd)
                except OSError as exc:
                    raise DatabaseIdentityError(
                        "Unable to fsync identity config directory after creation"
                    ) from exc
                child = os.open(component, flags, dir_fd=fd)
            info = os.fstat(child)
            if not stat.S_ISDIR(info.st_mode):
                os.close(child)
                raise DatabaseIdentityError(
                    f"identity config path component is not a directory: {component}"
                )
            is_final = index == len(parts[1:]) - 1
            # Mirror app.config custody hardening: only the .config component
            # and the final directory are ownership/mode-verified; intermediate
            # components (e.g. the root-owned "/Users" on macOS) are traversed
            # but not owned by the application.
            if component == ".config" or is_final:
                if info.st_uid != uid:
                    os.close(child)
                    raise DatabaseIdentityError(
                        f"identity config directory has unexpected owner: {component}"
                    )
                mode = stat.S_IMODE(info.st_mode)
                if is_final:
                    if mode != 0o700:
                        os.close(child)
                        raise DatabaseIdentityError(
                            "identity config directory must have exact mode 0700"
                        )
                elif component == ".config":
                    if mode & 0o700 != 0o700 or mode & 0o022:
                        os.close(child)
                        raise DatabaseIdentityError(
                            ".config directory must not be group/world-writable"
                        )
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def _ensure_config_dir() -> None:
    fd = _config_dir_fd(create=True)
    os.close(fd)


def _atomic_write_json(path: Path, payload: Dict[str, Any]) -> None:
    """Atomically write JSON to ``path`` (temp file + fsync + rename)."""
    _ensure_config_dir()
    directory = path.parent
    directory_fd = os.open(str(directory),
                           os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
                           | getattr(os, "O_CLOEXEC", 0))
    temp_name = None
    try:
        import secrets as _secrets
        temp_name = f".database_identity.{_secrets.token_hex(12)}.tmp"
        temp_path = directory / temp_name
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
        fd = os.open(str(temp_path), flags, 0o600)
        try:
            data = (json.dumps(payload, sort_keys=True, separators=(",", ":"),
                                 allow_nan=False) + "\n").encode("utf-8")
            view = memoryview(data)
            while view:
                written = os.write(fd, view)
                if written <= 0:
                    raise DatabaseIdentityError("short write while publishing identity manifest")
                view = view[written:]
            os.fsync(fd)
        finally:
            os.close(fd)
        try:
            os.chmod(str(temp_path), 0o600)
        except OSError:
            pass
        os.replace(str(temp_path), str(path))
        try:
            os.fsync(directory_fd)
        except OSError as exc:
            raise DatabaseIdentityError("Unable to fsync identity config directory") from exc
    finally:
        if temp_name is not None:
            try:
                os.unlink(str(directory / temp_name), dir_fd=directory_fd)
            except FileNotFoundError:
                pass
            except OSError:
                pass
        os.close(directory_fd)


def _read_json_file(path: Path) -> Optional[Dict[str, Any]]:
    """Read and parse a JSON file, verifying it is a regular owner-owned file."""
    try:
        fd = os.open(str(path),
                     os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0))
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise DatabaseIdentityError("identity file is inaccessible or is a symlink; refusing to read") from exc
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise DatabaseIdentityError("identity file must be a regular file")
        if info.st_uid != os.getuid():
            raise DatabaseIdentityError("identity file has unexpected owner")
        if stat.S_IMODE(info.st_mode) not in (0o600, 0o400):
            raise DatabaseIdentityError("identity file must have exact mode 0600 or 0400")
        data = b""
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            data += chunk
        if not data:
            return None
        return json.loads(data.decode("utf-8"))
    except DatabaseIdentityError:
        raise
    except (ValueError, UnicodeDecodeError) as exc:
        raise DatabaseIdentityError(f"identity file is malformed: {exc}") from exc
    finally:
        os.close(fd)


def _manifest_payload(entry: Dict[str, Any]) -> Dict[str, Any]:
    """Canonical payload signed for a manifest entry (excludes the signature).

    The path is the entry's own enrolled path, so signature verification is
    bound to the path under which the database was registered (not the caller's
    alias). Hardlink aliases resolve to the same entry via (dev, ino) and verify
    against that enrolled path.
    """
    # Include recovery_references in the signed payload if present
    payload = {
        "version": MANIFEST_VERSION,
        "path": entry["path"],
        "role": entry["role"],
        "fingerprint": entry["fingerprint"],
        "dev": entry["dev"],
        "ino": entry["ino"],
        "sequence": entry["sequence"],
        "registered_at": entry["registered_at"],
    }
    if "recovery_references" in entry:
        payload["recovery_references"] = entry["recovery_references"]
    return payload


def _read_manifest() -> Dict[str, Any]:
    manifest = _read_json_file(_get_manifest_path())
    if manifest is None:
        return {"version": MANIFEST_VERSION, "sequence": 0, "entries": {}}
    if not isinstance(manifest, dict) or manifest.get("version") != MANIFEST_VERSION:
        raise DatabaseIdentityError("identity manifest version is malformed or unsupported")
    entries = manifest.get("entries")
    if not isinstance(entries, dict):
        raise DatabaseIdentityError("identity manifest entries are malformed")
    return manifest


def _write_manifest(manifest: Dict[str, Any]) -> None:
    _atomic_write_json(_get_manifest_path(), manifest)


def _read_state() -> Dict[str, Any]:
    state = _read_json_file(_get_state_path())
    if state is None:
        return {}
    if not isinstance(state, dict):
        raise DatabaseIdentityError("identity rollback state is malformed")
    if not _verify_state_signature(state):
        raise DatabaseIdentityError(
            "identity rollback state signature is invalid; refusing to trust rollback state")
    return state


def _state_payload(state: Dict[str, Any]) -> Dict[str, Any]:
    """Canonical rollback-state payload signed for authentication (excludes sig)."""
    return {
        "version": 1,
        "entries": state.get("entries", {}),
    }


def _verify_state_signature(state: Dict[str, Any]) -> bool:
    if not isinstance(state.get("sig"), str):
        return False
    try:
        return verify_hmac(_state_payload(state), state["sig"])
    except (TypeError, ValueError, RuntimeError):
        return False


def _write_state(state: Dict[str, Any]) -> None:
    payload = dict(state)
    payload["sig"] = sign_payload(_state_payload(state))
    _atomic_write_json(_get_state_path(), payload)


def _canonical_path(db_path: str) -> str:
    return os.path.realpath(db_path)


def _file_identity(db_path: str) -> Optional[Dict[str, Any]]:
    """Return (dev, ino) for the database file, or None if it cannot be stated."""
    try:
        st = os.stat(db_path)
    except (FileNotFoundError, OSError):
        return None
    return {"dev": st.st_dev, "ino": st.st_ino}


def _application_id(conn: sqlite3.Connection) -> int:
    row = conn.execute("PRAGMA application_id").fetchone()
    return int(row[0]) if row else 0


def _bound_file(conn: sqlite3.Connection) -> str:
    """Return the canonical real path of the file the connection is bound to.

    SQLite's ``PRAGMA database_list`` reports the file each opened connection
    is actually reading, so this binds validation to the live connection's
    backing file rather than to a caller-supplied path that could be swapped
    between connection open and validation.
    """
    row = conn.execute("PRAGMA database_list").fetchone()
    if not row or not row[2]:
        raise DatabaseIdentityError(
            "connection is not bound to a regular database file; refusing to validate identity")
    return os.path.realpath(row[2])


def _set_application_id(conn: sqlite3.Connection, value: int) -> None:
    conn.execute(f"PRAGMA application_id = {int(value)}")


def _read_internal_role(conn: sqlite3.Connection) -> Optional[str]:
    try:
        row = conn.execute("SELECT role FROM database_identity WHERE id = 1").fetchone()
    except sqlite3.OperationalError:
        return None
    if row is None:
        return None
    return row[0]


def _find_entry(manifest: Dict[str, Any], canonical_path: str,
                identity: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Locate a manifest entry for a database.

    Primary key is the canonical real path (handles symlinks and path aliases).
    Fallback key is (device, inode) so hardlink aliases to an already-registered
    file resolve to the same identity. A copied file (new inode) is not found
    and fails closed as unregistered.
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


def _verify_entry_signature(entry: Dict[str, Any]) -> bool:
    if not isinstance(entry.get("sig"), str):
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


def _state_key(canonical_path: str, identity: Optional[Dict[str, Any]]) -> str:
    """Key the rollback state by the actual file identity (device:inode).

    Hardlinks share an inode and therefore share one high-water state; keying
    by canonical path alone would let a hardlink alias appear to have no
    recorded high-water state and spuriously fail closed.
    """
    if identity is not None:
        return f"{identity['dev']}:{identity['ino']}"
    return canonical_path


def _check_rollback(canonical_path: str, sequence: int,
                    identity: Optional[Dict[str, Any]] = None) -> None:
    """Reject a manifest sequence that has gone backward for this database.

    Also fails closed when the rollback high-water state is missing for an
    enrolled database: a deleted or never-initialized state file must not
    silently reset the trust boundary (R6-05).
    """
    state = _read_state()
    last = state.get(_state_key(canonical_path, identity))
    if last is None:
        raise DatabaseIdentityError(
            f"rollback high-water state missing for {canonical_path}; "
            "refusing to trust database without authenticated high-water state")
    try:
        last = int(last)
    except (TypeError, ValueError):
        last = None
    if last is not None and int(sequence) < last:
        raise DatabaseIdentityError(
            f"identity manifest rolled back for {canonical_path}; refusing to trust"
        )


def _record_sequence(canonical_path: str, sequence: int,
                     identity: Optional[Dict[str, Any]] = None) -> None:
    state = _read_state()
    key = _state_key(canonical_path, identity)
    try:
        last = int(state.get(key, 0) or 0)
    except (TypeError, ValueError):
        last = 0
    if int(sequence) > last:
        state[key] = int(sequence)
        _write_state(state)


def enroll_database(conn: sqlite3.Connection, db_path: str, role: str,
                     recovery_references: Optional[List[str]] = None) -> str:
    """Enroll (or re-validate) a database's role in the external manifest.

    The manifest is authoritative: a database cannot establish its own
    trusted identity by claiming a role in a table. An existing registration
    is never silently relabeled; a conflicting role or a replaced database
    file is rejected.
    
    Optional `recovery_references` is a list of pre-authorized recovery
    strings that can be used with reestablish_integrity_baseline to recover
    a missing integrity baseline. These are stored in the signed manifest
    and cannot be modified without invalidating the signature.
    
    Returns the canonical database path.
    """
    if role not in CLASSIFIED_DB_ROLES:
        raise DatabaseIdentityError(f"unknown database role {role!r}")
    canonical_path = _canonical_path(db_path)
    identity = _file_identity(canonical_path)

    # Ensure the internal cross-check table exists.
    conn.execute(DATABASE_IDENTITY_SQL)

    # Persist a stable, content-independent fingerprint in the database
    # header (PRAGMA application_id). Survives normal writes/restarts;
    # differs when the file is replaced. Never derived from the filename.
    app_id = _application_id(conn)
    if app_id == 0:
        app_id = random.getrandbits(31)
        _set_application_id(conn, app_id)
    fingerprint = str(app_id)

    manifest = _read_manifest()
    entry = _find_entry(manifest, canonical_path, identity)

    if entry is not None:
        # Replacement/tampering through the independently signed fingerprint.
        if not _verify_entry_signature(entry):
            raise DatabaseIdentityError("existing identity manifest entry is unsigned/tampered")
        existing_fingerprint = str(entry.get("fingerprint", ""))
        if existing_fingerprint != fingerprint:
            raise DatabaseIdentityError(
                "database file was replaced or tampered; identity fingerprint mismatch"
            )
        existing_role = entry.get("role")
        if existing_role not in CLASSIFIED_DB_ROLES:
            raise DatabaseIdentityError("existing manifest role is malformed")
        if existing_role != role:
            raise DatabaseIdentityError(
                f"database already classified as {existing_role}; refusing to relabel to {role}"
            )
        # Idempotent re-enrollment: keep the existing entry (including any recovery_references).
        return canonical_path

    # First-time enrollment: write a fresh signed manifest entry.
    state = _read_state()
    try:
        last = int(state.get(canonical_path, 0) or 0)
    except (TypeError, ValueError):
        last = 0
    sequence = last + 1
    from datetime import datetime, timezone

    entry = {
        "path": canonical_path,
        "role": role,
        "fingerprint": fingerprint,
        "dev": identity["dev"] if identity else None,
        "ino": identity["ino"] if identity else None,
        "sequence": sequence,
        "registered_at": datetime.now(timezone.utc).timestamp(),
    }
    if recovery_references:
        # Validate recovery references: non-empty strings, reasonable length
        validated_refs = []
        for ref in recovery_references:
            if not isinstance(ref, str) or not ref.strip():
                raise DatabaseIdentityError("recovery_reference must be a non-empty string")
            if len(ref) > 200:
                raise DatabaseIdentityError("recovery_reference exceeds maximum length of 200 characters")
            validated_refs.append(ref.strip())
        if validated_refs:
            entry["recovery_references"] = validated_refs

    entry["sig"] = sign_payload(_manifest_payload(entry))
    manifest["entries"][canonical_path] = entry
    manifest["sequence"] = int(manifest.get("sequence", 0)) + 1
    _write_manifest(manifest)
    _record_sequence(canonical_path, sequence, identity)

    # Internal cross-check row: matches the manifest, never contradicts it.
    _classify_internal(conn, role)
    return canonical_path


def _classify_internal(conn: sqlite3.Connection, role: str) -> None:
    """Insert or validate the internal database_identity cross-check row.

    Never silently relabels: a conflicting existing row is rejected.
    """
    row = conn.execute("SELECT role FROM database_identity WHERE id = 1").fetchone()
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).timestamp()
    if row is None:
        conn.execute(
            """INSERT INTO database_identity
               (id, role, role_source, initialized_at, classifier)
               VALUES (1, ?, 'explicit', ?, 'trusted_identity')
               ON CONFLICT(id) DO NOTHING""",
            (role, now),
        )
    else:
        existing = row[0]
        if existing not in CLASSIFIED_DB_ROLES:
            raise DatabaseIdentityError(
                f"database role is malformed ({existing!r}); refusing to relabel"
            )
        if existing != role:
            raise DatabaseIdentityError(
                f"database already classified as {existing}; refusing to relabel to {role}"
            )


def validate_database_identity(
    conn: sqlite3.Connection,
    db_path: str,
    *,
    expected_role: str,
) -> str:
    """Central identity boundary. Fail closed on any ambiguity.

    ``expected_role`` is a required keyword argument: an omitted role never
    means "accept either role." Validates the externally signed manifest entry
    for the database, cross-checks the in-database fingerprint and internal
    role row, and requires exactly ``expected_role``.

    The connection is bound to the file it actually opened
    (``PRAGMA database_list``); the caller-supplied ``db_path`` must refer to
    that same file, so a connection opened on one database cannot be reused to
    validate a different one.

    Returns the validated role. Raises ``DatabaseIdentityError`` on any
    missing, malformed, duplicated, conflicting, altered, or unverifiable
    identity information.
    """
    if expected_role not in CLASSIFIED_DB_ROLES:
        raise DatabaseIdentityError(
            f"expected_role must be one of {sorted(CLASSIFIED_DB_ROLES)}, got {expected_role!r}")

    # The file this connection is actually bound to, per SQLite itself.
    bound_file = _bound_file(conn)
    canonical_path = _canonical_path(db_path)
    if canonical_path != bound_file:
        raise DatabaseIdentityError(
            f"connection is bound to {bound_file!r}, not the requested {canonical_path!r}; "
            "refusing to validate a mismatched database")

    identity = _file_identity(bound_file)

    manifest = _read_manifest()
    entry = _find_entry(manifest, canonical_path, identity)
    if entry is None:
        raise DatabaseIdentityError(
            "database is unclassified; initialize it with an explicit role via "
            "init_db(..., role='PRODUCTION'|'SHADOW_SIM') before state access"
        )

    if not _verify_entry_signature(entry):
        raise DatabaseIdentityError(
            "identity manifest entry signature is invalid; refusing to trust database"
        )

    _check_rollback(canonical_path, entry.get("sequence", 0), identity)

    # Fingerprint binds the identity to the actual database file, not its name.
    current_app_id = _application_id(conn)
    if str(current_app_id) != str(entry.get("fingerprint", "")):
        raise DatabaseIdentityError(
            "database fingerprint mismatch; file was replaced, copied, or tampered"
        )

    # dev/inode detect replacement at the same path (new inode).
    if identity is not None:
        if entry.get("dev") != identity["dev"] or entry.get("ino") != identity["ino"]:
            raise DatabaseIdentityError(
                "database file identity (device/inode) mismatch; file was replaced"
            )

    role = entry.get("role")
    if role not in CLASSIFIED_DB_ROLES:
        raise DatabaseIdentityError(f"manifest database role is malformed: {role!r}")

    # Cross-check the in-database role row against the signed manifest.
    internal_role = _read_internal_role(conn)
    if internal_role is not None and internal_role != role:
        raise DatabaseIdentityError(
            "database internal role conflicts with the signed identity manifest; "
            "tampering detected"
        )

    if role != expected_role:
        raise DatabaseIdentityError(
            f"database role mismatch: expected {expected_role}, database is {role}")

    _record_sequence(canonical_path, int(entry.get("sequence", 0)), identity)
    return role


def authorize_recovery_reference(
    conn: sqlite3.Connection,
    db_path: str,
    recovery_reference: str,
    *,
    expected_role: str,
) -> None:
    """Authorize an additional recovery reference for an enrolled database.

    This function adds a new authorized recovery reference to the identity
    manifest entry for the database. The manifest is re-signed, so the new
    reference becomes part of the tamper-evident record.

    Requires full identity validation (role, fingerprint, dev:inode, signature)
    before adding the reference. The connection must be bound to the enrolled
    database file.

    This is the only way to add new recovery references after initial enrollment.
    """
    if expected_role not in CLASSIFIED_DB_ROLES:
        raise DatabaseIdentityError(
            f"expected_role must be one of {sorted(CLASSIFIED_DB_ROLES)}, got {expected_role!r}")

    if not isinstance(recovery_reference, str) or not recovery_reference.strip():
        raise DatabaseIdentityError("recovery_reference must be a non-empty string")
    if len(recovery_reference) > 200:
        raise DatabaseIdentityError("recovery_reference exceeds maximum length of 200 characters")
    recovery_reference = recovery_reference.strip()

    # Full identity validation (same as validate_database_identity)
    bound_file = _bound_file(conn)
    canonical_path = _canonical_path(db_path)
    if canonical_path != bound_file:
        raise DatabaseIdentityError(
            f"connection is bound to {bound_file!r}, not the requested {canonical_path!r}; "
            "refusing to validate a mismatched database")

    identity = _file_identity(bound_file)

    manifest = _read_manifest()
    entry = _find_entry(manifest, canonical_path, identity)
    if entry is None:
        raise DatabaseIdentityError(
            "database is unclassified; cannot authorize recovery reference")

    if not _verify_entry_signature(entry):
        raise DatabaseIdentityError(
            "identity manifest entry signature is invalid; refusing to trust database")

    _check_rollback(canonical_path, entry.get("sequence", 0), identity)

    current_app_id = _application_id(conn)
    if str(current_app_id) != str(entry.get("fingerprint", "")):
        raise DatabaseIdentityError(
            "database fingerprint mismatch; file was replaced, copied, or tampered")

    if identity is not None:
        if entry.get("dev") != identity["dev"] or entry.get("ino") != identity["ino"]:
            raise DatabaseIdentityError(
                "database file identity (device/inode) mismatch; file was replaced")

    role = entry.get("role")
    if role not in CLASSIFIED_DB_ROLES:
        raise DatabaseIdentityError(f"manifest database role is malformed: {role!r}")

    if role != expected_role:
        raise DatabaseIdentityError(
            f"database role mismatch: expected {expected_role}, database is {role}")

    internal_role = _read_internal_role(conn)
    if internal_role is not None and internal_role != role:
        raise DatabaseIdentityError(
            "database internal role conflicts with the signed identity manifest; "
            "tampering detected")

    # Add the new recovery reference
    existing_refs = entry.get("recovery_references", [])
    if not isinstance(existing_refs, list):
        existing_refs = []
    if recovery_reference not in existing_refs:
        existing_refs.append(recovery_reference)
        entry["recovery_references"] = existing_refs
        # Re-sign the entry with the updated recovery_references
        entry["sig"] = sign_payload(_manifest_payload(entry))
        manifest["entries"][canonical_path] = entry
        manifest["sequence"] = int(manifest.get("sequence", 0)) + 1
        _write_manifest(manifest)

    _record_sequence(canonical_path, int(entry.get("sequence", 0)), identity)


__all__ = [
    "DatabaseIdentityError",
    "DB_ROLE_PRODUCTION",
    "DB_ROLE_SHADOW_SIM",
    "CLASSIFIED_DB_ROLES",
    "DATABASE_IDENTITY_SQL",
    "enroll_database",
    "validate_database_identity",
    "authorize_recovery_reference",
    "_get_manifest_path",
    "_get_state_path",
]
