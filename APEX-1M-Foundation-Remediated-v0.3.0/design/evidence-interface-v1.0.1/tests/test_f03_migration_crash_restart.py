"""F-03 crash-safe migration: subprocess termination + restart verification.

These tests replace the in-memory crash-test anchor with a file-backed,
persistent anchor and use actual subprocess termination (via crash_driver.py)
so that the database, checkpoint sidecar and anchor file survive a simulated
process crash. A fresh ReplayStore is then reopened to verify crash-safety.

For each of the seven migration fault-injection points the test asserts the
exact expected outcome: either the store safely resumes and migration
completes, or it fails closed with RecoveryRequired. After every crash the
database digest, checkpoint digest, anchor digest and anchor generation are
asserted independently of ReplayStore (read directly from files), so a
self-verifying store cannot cheat.

Crash-point outcome matrix (legacy, unmigrated store):

    before_legacy_verify             -> reopen opens (migration resumes)
    after_legacy_verify              -> reopen opens (migration resumes)
    before_schema_change             -> reopen opens (migration resumes)
    after_schema_change_before_commit -> reopen opens (DDL rolled back)
    after_db_commit_before_checkpoint -> reopen fails closed (RecoveryRequired)
    after_checkpoint_before_anchor    -> reopen fails closed (RecoveryRequired)
    after_anchor_before_complete     -> reopen opens (migration complete)

Rationale: the SQLite schema change is committed first (historical rows keep
NULL provenance). The checkpoint sidecar and independent external anchor are
updated only after the database transaction commits, so a crash leaves the
store in a known, verifiable state: either still-legacy and re-verifiable,
or migrated and fail-closed on digest mismatch.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from evidence_interface.anchor import AnchorState
from evidence_interface.enums import RecoveryState
from evidence_interface.replay import RecoveryRequired, ReplayStore
from tests.support import FileBackedAnchor

ROOT = Path(__file__).resolve().parent.parent
DRIVER = ROOT / "tests" / "crash_driver.py"
from tests.crash_driver import CRASH_EXIT_CODE  # noqa: E402

CRASH_POINTS = [
    "before_legacy_verify",
    "after_legacy_verify",
    "before_schema_change",
    "after_schema_change_before_commit",
    "after_db_commit_before_checkpoint",
    "after_checkpoint_before_anchor",
    "after_anchor_before_complete",
]

# crash_point -> expected outcome after crash + reopen.
#   reopen_ok: whether ReplayStore opens successfully on reopen.
#   schema_migrated: whether provenance columns exist on disk after the crash.
#   checkpoint_same_as_pre: whether checkpoint digest equals pre-crash digest.
#   anchor_same_as_pre: whether anchor state equals pre-crash state.
# Rationale:
#   * before_legacy_verify, after_legacy_verify, before_schema_change,
#     after_schema_change_before_commit, after_anchor_before_complete:
#       the store reopens and migration completes (or DDL rolled back then
#       re-migrated). Digest/checkpoint/anchor end consistent.
#   * after_db_commit_before_checkpoint: schema committed (12 cols) but
#     checkpoint/anchor still legacy -> digest mismatch -> fail closed.
#   * after_checkpoint_before_anchor: checkpoint updated to migrated digest
#     but anchor still legacy -> mismatch -> fail closed.
EXPECTED_REOPEN = {
    "before_legacy_verify": dict(reopen_ok=True, schema_migrated=True,
        checkpoint_same_as_pre=False, anchor_same_as_pre=False),
    "after_legacy_verify": dict(reopen_ok=True, schema_migrated=True,
        checkpoint_same_as_pre=False, anchor_same_as_pre=False),
    "before_schema_change": dict(reopen_ok=True, schema_migrated=True,
        checkpoint_same_as_pre=False, anchor_same_as_pre=False),
    "after_schema_change_before_commit": dict(reopen_ok=True,
        schema_migrated=True, checkpoint_same_as_pre=False,
        anchor_same_as_pre=False),
    "after_db_commit_before_checkpoint": dict(reopen_ok=False,
        schema_migrated=True, checkpoint_same_as_pre=True,
        anchor_same_as_pre=True),
    "after_checkpoint_before_anchor": dict(reopen_ok=False,
        schema_migrated=True, checkpoint_same_as_pre=False,
        anchor_same_as_pre=True),
    "after_anchor_before_complete": dict(reopen_ok=True,
        schema_migrated=True, checkpoint_same_as_pre=False,
        anchor_same_as_pre=False),
}

LEGACY_COLUMNS = {
    "stream_id", "sequence", "evidence_id", "capture_id",
    "content_hash", "payload_sha256", "capture_timestamp",
    "broker_trade_date", "validation_timestamp",
}
PROVENANCE_COLUMNS = {
    "clock_source_id", "clock_sample_id", "clock_uncertainty_ms",
}
ZERO_DIGEST = "0" * 64


# ---------------------------------------------------------------------------
# Independent file-based digest helpers (do not route through ReplayStore,
# so a self-verifying store cannot cheat its own checks).
# ---------------------------------------------------------------------------

def _file_db_digest(db_path: Path) -> str:
    """Recompute the ledger digest directly from the db file.

    Mirrors ReplayStore._database_digest column ordering (legacy 9 columns
    first, then the 3 provenance columns when present) so results match the
    in-store digest exactly.
    """
    conn = sqlite3.connect(str(db_path))
    try:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(records)").fetchall()}
        base_cols = [
            "stream_id", "sequence", "evidence_id", "capture_id",
            "content_hash", "payload_sha256", "capture_timestamp",
            "broker_trade_date", "validation_timestamp",
        ]
        prov_cols = ["clock_source_id", "clock_sample_id", "clock_uncertainty_ms"]
        select_cols = [c for c in base_cols if c in columns] + \
            [c for c in prov_cols if c in columns]
        rows = conn.execute(
            "SELECT %s FROM records ORDER BY stream_id,sequence"
            % ",".join(select_cols)).fetchall()
        state = conn.execute(
            "SELECT state,generation,proof_sha256,proof_highwater,transition_id "
            "FROM recovery_state WHERE singleton=1").fetchone()
        if state is None:
            raise RecoveryRequired("recovery state missing")
        nonces = conn.execute(
            "SELECT nonce,permit_id,transition_id FROM recovery_nonces "
            "ORDER BY nonce").fetchall()
    finally:
        conn.close()
    raw = json.dumps([rows, state, nonces], ensure_ascii=True,
                     separators=(",", ":")).encode("ascii")
    return hashlib.sha256(raw).hexdigest()


def _file_checkpoint_digest(cp_path: Path):
    obj = json.loads(cp_path.read_text(encoding="utf-8"))
    return obj["database_sha256"]


def _file_anchor_state(anchor_path: Path):
    obj = json.loads(anchor_path.read_text(encoding="utf-8"))
    return AnchorState(int(obj["generation"]), str(obj["database_sha256"]))


def _legacy_columns(db_path: Path):
    conn = sqlite3.connect(str(db_path))
    try:
        return {row[1] for row in conn.execute("PRAGMA table_info(records)").fetchall()}
    finally:
        conn.close()


def _build_legacy_store(tmp_path: Path):
    """Build a pre-provenance store (9-column records table) backed by a
    file-backed anchor. Returns (db_path, cp_path, anchor_path).
    """
    db = tmp_path / "legacy.sqlite"
    cp = tmp_path / "legacy.checkpoint.json"
    anchor_path = tmp_path / "anchor.json"
    anchor = FileBackedAnchor(anchor_path)

    conn = sqlite3.connect(str(db))
    try:
        conn.executescript("""
          PRAGMA journal_mode=WAL;
          PRAGMA synchronous=FULL;
          CREATE TABLE records(
            stream_id TEXT NOT NULL, sequence INTEGER NOT NULL,
            evidence_id TEXT NOT NULL, capture_id TEXT NOT NULL,
            content_hash TEXT NOT NULL, payload_sha256 TEXT NOT NULL, capture_timestamp TEXT NOT NULL,
            broker_trade_date TEXT NOT NULL, validation_timestamp TEXT NOT NULL,
            UNIQUE(stream_id, sequence), UNIQUE(stream_id, evidence_id),
            UNIQUE(stream_id, capture_id));
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(singleton=1), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
          CREATE TABLE recovery_nonces(nonce TEXT PRIMARY KEY, permit_id TEXT UNIQUE NOT NULL, transition_id TEXT NOT NULL);
          INSERT INTO recovery_state VALUES(1,'READY',0,NULL,0,NULL);
          INSERT INTO records VALUES('broker|server|account|-|-|account_snapshot',1,'ev-legacy','cap-legacy',
            'aaaa','bbbb','2026-01-05T12:00:00.000000Z','2026-01-05','2026-01-05T12:00:00.000000Z');
        """)
        rows = conn.execute(
            "SELECT stream_id,sequence,evidence_id,capture_id,content_hash,payload_sha256,"
            "capture_timestamp,broker_trade_date,validation_timestamp FROM records ORDER BY stream_id,sequence"
        ).fetchall()
        state = conn.execute(
            "SELECT state,generation,proof_sha256,proof_highwater,transition_id FROM recovery_state WHERE singleton=1"
        ).fetchone()
        nonces = conn.execute(
            "SELECT nonce,permit_id,transition_id FROM recovery_nonces ORDER BY nonce"
        ).fetchall()
        digest = hashlib.sha256(
            json.dumps([rows, state, nonces], ensure_ascii=True, separators=(",", ":"),
                       sort_keys=False).encode("ascii")).hexdigest()
    finally:
        conn.close()

    cp.write_text(
        json.dumps({"schema_version": "1", "database_sha256": digest}, sort_keys=True,
                   separators=(",", ":")) + "\n", encoding="utf-8")
    assert anchor.initialize(digest)
    return db, cp, anchor_path


def _run_crash_driver(crash_point: str, db: Path, cp: Path, anchor_path: Path):
    """Terminate a subprocess mid-migration at the given fault point.

    Returns the completed subprocess result. Expects exit code 1
    (simulated crash or clean fail-closed), never 2 (unexpected error).
    """
    result = subprocess.run(
        [sys.executable, str(DRIVER), crash_point, str(db), str(cp), str(anchor_path)],
        capture_output=True, text=True, timeout=60,
    )
    return result


def _reopen(db: Path, cp: Path, anchor_path: Path):
    """Reopen the store after a simulated crash (fresh process simulation)."""
    anchor = FileBackedAnchor(anchor_path)
    return ReplayStore(db, cp, anchor=anchor)


def _assert_store_not_reset(anchor_path: Path, cp: Path, pre_anchor: AnchorState):
    """Anchor must not have been silently reset or zeroed; checkpoint not zeroed."""
    post_anchor = _file_anchor_state(anchor_path)
    assert post_anchor.generation >= pre_anchor.generation, (
        "anchor generation must not decrease: %s < %s" % (post_anchor, pre_anchor))
    assert post_anchor.database_sha256 != ZERO_DIGEST, "anchor digest must not be zeroed"
    if cp.is_file():
        obj = json.loads(cp.read_text(encoding="utf-8").strip())
        assert obj.get("database_sha256") != ZERO_DIGEST, "checkpoint digest must not be zeroed"


def _assert_historical_provenance_null(db: Path, columns: set):
    if PROVENANCE_COLUMNS <= columns:
        conn = sqlite3.connect(str(db))
        try:
            row = conn.execute(
                "SELECT clock_source_id, clock_sample_id, clock_uncertainty_ms "
                "FROM records WHERE evidence_id = 'ev-legacy'").fetchone()
        finally:
            conn.close()
        assert row == (None, None, None), "historical provenance must be NULL, never fabricated"


# ---------------------------------------------------------------------------
# Subprocess crash-injection tests
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("crash_point", CRASH_POINTS)
def test_crash_subprocess_terminates_abruptly(tmp_path, crash_point):
    """The subprocess must terminate abruptly (exit code 86) at the
    configured crash point. os._exit bypasses Python exception handling,
    finally blocks, and normal connection cleanup, so no traceback is
    printed to stderr and no graceful cleanup occurs.

    An unexpected error (exit 2) or a caught exception (exit 1) is a test
    failure, never swallowed.
    """
    db, cp, anchor_path = _build_legacy_store(tmp_path)
    result = _run_crash_driver(crash_point, db, cp, anchor_path)
    assert result.returncode == CRASH_EXIT_CODE, (
        "crash driver exited %d for %s; expected %d\nstderr:\n%s"
        % (result.returncode, crash_point, CRASH_EXIT_CODE, result.stderr))
    # os._exit produces no traceback; stderr should be empty.
    assert result.stderr == "", (
        "unexpected stderr on abrupt termination: %r" % result.stderr)


@pytest.mark.parametrize("crash_point", CRASH_POINTS)
def test_crash_restart_exact_outcome_and_digests(tmp_path, crash_point):
    """Reopen after each crash point: exact expected outcome, digests asserted.

    Verifies the store never accepts unverified data: each crash point either
    resumes to a consistent migrated state or fails closed with RecoveryRequired.
    Database digest, checkpoint digest, anchor digest and anchor generation are
    asserted independently of ReplayStore (read directly from files).
    """
    db, cp, anchor_path = _build_legacy_store(tmp_path)

    pre_db_digest = _file_db_digest(db)
    pre_checkpoint_digest = _file_checkpoint_digest(cp)
    pre_anchor = _file_anchor_state(anchor_path)

    # Simulate the crash in a subprocess.
    result = _run_crash_driver(crash_point, db, cp, anchor_path)
    assert result.returncode == CRASH_EXIT_CODE, (
        "crash driver exited %d for %s\nstderr:\n%s"
        % (result.returncode, crash_point, result.stderr))

    # Reopen with a fresh store (simulating process restart).
    exp = EXPECTED_REOPEN[crash_point]
    store = None
    try:
        store = _reopen(db, cp, anchor_path)
    except RecoveryRequired:
        store = None

    # Anchor/checkpoint must never be silently reset or zeroed.
    _assert_store_not_reset(anchor_path, cp, pre_anchor)

    if exp["reopen_ok"]:
        # Store resumed and migration completed.
        assert store is not None, (
            "%s: expected store to reopen successfully, but it failed closed"
            % crash_point)
        columns = _legacy_columns(db)
        assert PROVENANCE_COLUMNS <= columns, (
            "%s: provenance columns missing after successful resume"
            % crash_point)
        _assert_historical_provenance_null(db, columns)
        post_db = _file_db_digest(db)
        post_cp = _file_checkpoint_digest(cp)
        post_anchor = _file_anchor_state(anchor_path)
        assert post_db == post_cp, (
            "%s: db digest != checkpoint digest after resume" % crash_point)
        assert post_db == post_anchor.database_sha256, (
            "%s: db digest != anchor digest after resume" % crash_point)
        assert store.high_watermark(
            "broker|server|account|-|-|account_snapshot") >= 0
        assert store.recovery_state().value == RecoveryState.READY.value
    else:
        # Fail closed: unverified/tampered state must NOT be accepted.
        assert store is None, (
            "%s: expected RecoveryRequired on reopen, but store opened"
            % crash_point)
        columns = _legacy_columns(db)
        assert (PROVENANCE_COLUMNS <= columns) == exp["schema_migrated"], (
            "%s: schema migration state unexpected" % crash_point)
        assert (_file_checkpoint_digest(cp) == pre_checkpoint_digest) == exp[
            "checkpoint_same_as_pre"], (
            "%s: checkpoint digest unexpectedly changed" % crash_point)
        assert (_file_anchor_state(anchor_path) == pre_anchor) == exp[
            "anchor_same_as_pre"], (
            "%s: anchor state unexpectedly changed" % crash_point)
        # Historical rows keep NULL provenance when columns exist.
        _assert_historical_provenance_null(db, columns)


@pytest.mark.parametrize("crash_point", CRASH_POINTS)
def test_crash_restart_never_accepts_tampered_db(tmp_path, crash_point):
    """Even after a crash at any point, a tampered legacy DB stays rejected."""
    db, cp, anchor_path = _build_legacy_store(tmp_path)
    pre_checkpoint_digest = _file_checkpoint_digest(cp)
    pre_anchor = _file_anchor_state(anchor_path)

    # Tamper the database before the crash.
    conn = sqlite3.connect(str(db))
    try:
        conn.execute(
            "UPDATE records SET evidence_id = 'ev-tampered' WHERE evidence_id = 'ev-legacy'"
        )
        conn.commit()
    finally:
        conn.close()

    # Crash at the given point (or fail closed immediately if legacy
    # verification fails before reaching the crash point).
    result = _run_crash_driver(crash_point, db, cp, anchor_path)
    assert result.returncode in (CRASH_EXIT_CODE, 1), (
        "crash driver exited %d for tampered db at %s; expected %d or 1\nstderr:\n%s"
        % (result.returncode, crash_point, CRASH_EXIT_CODE, result.stderr))

    # Reopen: must still reject the tampered database.
    try:
        _reopen(db, cp, anchor_path)
        pytest.fail("%s: tampered database was accepted after crash" % crash_point)
    except RecoveryRequired:
        pass

    # Schema, checkpoint and anchor must all be unchanged.
    assert _legacy_columns(db) == LEGACY_COLUMNS
    assert _file_checkpoint_digest(cp) == pre_checkpoint_digest
    assert _file_anchor_state(anchor_path) == pre_anchor


def test_migration_idempotent_after_crash_recovery(tmp_path):
    """Reopening an already-migrated store must not re-migrate or reset state."""
    db, cp, anchor_path = _build_legacy_store(tmp_path)
    store1 = _reopen(db, cp, anchor_path)
    cp_after_first = cp.read_bytes()
    anchor_after_first = _file_anchor_state(anchor_path)

    # Reopen: migration is a no-op (columns already present).
    store2 = _reopen(db, cp, anchor_path)

    assert cp.read_bytes() == cp_after_first
    assert _file_anchor_state(anchor_path) == anchor_after_first
    columns = _legacy_columns(db)
    assert PROVENANCE_COLUMNS <= columns
    conn = sqlite3.connect(str(db))
    try:
        row = conn.execute(
            "SELECT clock_source_id, clock_sample_id, clock_uncertainty_ms "
            "FROM records WHERE evidence_id = 'ev-legacy'").fetchone()
    finally:
        conn.close()
    assert row == (None, None, None)
