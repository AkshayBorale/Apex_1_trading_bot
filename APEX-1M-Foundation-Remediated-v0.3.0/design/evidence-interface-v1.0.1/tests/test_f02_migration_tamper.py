"""Reproduction test for F-02: migration blesses a tampered legacy database.

This test confirms the vulnerability: when a legacy database is tampered
before the first upgraded startup, the migration calculates a new digest
from the tampered database, rewrites the checkpoint, and advances the
external anchor — so _verify_existing() then accepts the tampered state.

The test MUST fail against the unfixed implementation and pass after the
correction (legacy DB verified against checkpoint+anchor BEFORE mutation).
"""
import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from evidence_interface.replay import ReplayStore, RecoveryRequired
from evidence_interface.enums import RecoveryState
from tests.support import MemoryAnchor


def _legacy_store(tmp_path):
    """Build a pre-provenance store (9-column records table) and return paths."""
    db = tmp_path / "legacy.sqlite"
    cp = tmp_path / "legacy.checkpoint.json"
    anchor = MemoryAnchor()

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
                       sort_keys=False).encode("ascii")
        ).hexdigest()
    finally:
        conn.close()

    cp.write_text(
        json.dumps({"schema_version": "1", "database_sha256": digest}, sort_keys=True,
                   separators=(",", ":")) + "\n", encoding="utf-8")
    assert anchor.initialize(digest)
    return db, cp, anchor


def test_tampered_legacy_database_is_rejected_during_migration(tmp_path):
    """F-02 reproduction: tampered legacy DB must NOT be accepted by migration."""
    db, cp, anchor = _legacy_store(tmp_path)

    # Preserve original checkpoint bytes and external anchor state.
    original_checkpoint = cp.read_bytes()
    original_anchor = anchor.read()

    # Tamper: modify a protected record field directly in SQLite.
    conn = sqlite3.connect(str(db))
    try:
        conn.execute(
            "UPDATE records SET evidence_id = 'ev-tampered' WHERE evidence_id = 'ev-legacy'"
        )
        conn.commit()
    finally:
        conn.close()

    # Leave the original checkpoint and anchor untouched.
    assert cp.read_bytes() == original_checkpoint

    # Attempt to open the store with the new ReplayStore.
    with pytest.raises(Exception) as exc_info:
        ReplayStore(db, cp, anchor=anchor)

    # Must fail closed with RecoveryRequired.
    from evidence_interface.replay import RecoveryRequired
    assert isinstance(exc_info.value, RecoveryRequired)

    # Verify the database schema has not been modified (no provenance columns added).
    conn = sqlite3.connect(str(db))
    try:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(records)").fetchall()}
    finally:
        conn.close()
    assert columns == {
        "stream_id", "sequence", "evidence_id", "capture_id",
        "content_hash", "payload_sha256", "capture_timestamp",
        "broker_trade_date", "validation_timestamp",
    }, "schema must not be altered when legacy verification fails"

    # Verify the checkpoint bytes are exactly unchanged.
    assert cp.read_bytes() == original_checkpoint, "checkpoint must not be rewritten"

    # Verify the external anchor state is exactly unchanged.
    assert anchor.read() == original_anchor, "anchor must not be advanced"

    # Verify the tampered row has not been rewritten back.
    conn = sqlite3.connect(str(db))
    try:
        row = conn.execute(
            "SELECT evidence_id FROM records WHERE sequence = 1"
        ).fetchone()
    finally:
        conn.close()
    assert row == ("ev-tampered",), "tampered row must not be silently repaired"


def test_untampered_legacy_database_migrates_cleanly(tmp_path):
    """A valid legacy store must still migrate successfully after the fix."""
    db, cp, anchor = _legacy_store(tmp_path)
    store = ReplayStore(db, cp, anchor=anchor)

    # Migration added provenance columns; historical row has NULL provenance.
    conn = sqlite3.connect(str(db))
    try:
        row = conn.execute(
            "SELECT clock_source_id, clock_sample_id, clock_uncertainty_ms "
            "FROM records WHERE evidence_id = 'ev-legacy'"
        ).fetchone()
    finally:
        conn.close()
    assert row == (None, None, None)
    assert store.high_watermark("broker|server|account|-|-|account_snapshot") == 1
    assert store.recovery_state().value == RecoveryState.READY.value


# ---------------------------------------------------------------------------
# Additional F-02 tampering variations
# ---------------------------------------------------------------------------

def test_tampered_sequence_rejected(tmp_path):
    db, cp, anchor = _legacy_store(tmp_path)
    original_checkpoint = cp.read_bytes()
    original_anchor = anchor.read()

    conn = sqlite3.connect(str(db))
    try:
        conn.execute("UPDATE records SET sequence = 99 WHERE sequence = 1")
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)

    assert _legacy_columns(db) == {
        "stream_id", "sequence", "evidence_id", "capture_id",
        "content_hash", "payload_sha256", "capture_timestamp",
        "broker_trade_date", "validation_timestamp",
    }
    assert cp.read_bytes() == original_checkpoint
    assert anchor.read() == original_anchor


def test_tampered_payload_digest_rejected(tmp_path):
    db, cp, anchor = _legacy_store(tmp_path)
    original_checkpoint = cp.read_bytes()
    original_anchor = anchor.read()

    conn = sqlite3.connect(str(db))
    try:
        conn.execute("UPDATE records SET content_hash = 'cccc' WHERE content_hash = 'aaaa'")
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)

    assert _legacy_columns(db) == {
        "stream_id", "sequence", "evidence_id", "capture_id",
        "content_hash", "payload_sha256", "capture_timestamp",
        "broker_trade_date", "validation_timestamp",
    }
    assert cp.read_bytes() == original_checkpoint
    assert anchor.read() == original_anchor


def test_tampered_capture_timestamp_rejected(tmp_path):
    db, cp, anchor = _legacy_store(tmp_path)
    original_checkpoint = cp.read_bytes()
    original_anchor = anchor.read()

    conn = sqlite3.connect(str(db))
    try:
        conn.execute(
            "UPDATE records SET capture_timestamp = '2026-01-05T13:00:00.000000Z'"
        )
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)

    assert cp.read_bytes() == original_checkpoint
    assert anchor.read() == original_anchor


def test_checkpoint_database_mismatch_rejected(tmp_path):
    """Checkpoint digest does not match the (untampered) database digest."""
    db, cp, anchor = _legacy_store(tmp_path)
    original_checkpoint = cp.read_bytes()
    original_anchor = anchor.read()

    cp.write_text(
        json.dumps({"schema_version": "1", "database_sha256": "0" * 64}, sort_keys=True,
                   separators=(",", ":")) + "\n", encoding="utf-8")

    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)

    assert _legacy_columns(db) == {
        "stream_id", "sequence", "evidence_id", "capture_id",
        "content_hash", "payload_sha256", "capture_timestamp",
        "broker_trade_date", "validation_timestamp",
    }
    assert anchor.read() == original_anchor


def test_anchor_database_mismatch_rejected(tmp_path):
    """External anchor digest does not match the (untampered) database digest."""
    db, cp, anchor = _legacy_store(tmp_path)
    original_checkpoint = cp.read_bytes()
    original_anchor = anchor.read()

    # Advance the anchor to a bogus digest without touching the database.
    current = anchor.read()
    anchor.advance(current.generation, current.database_sha256, "ffff" * 32)
    post_advance_anchor = anchor.read()

    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)

    assert _legacy_columns(db) == {
        "stream_id", "sequence", "evidence_id", "capture_id",
        "content_hash", "payload_sha256", "capture_timestamp",
        "broker_trade_date", "validation_timestamp",
    }
    assert cp.read_bytes() == original_checkpoint
    # Anchor must not be further advanced by the failed migration.
    assert anchor.read() == post_advance_anchor


def test_invalid_checkpoint_format_rejected(tmp_path):
    db, cp, anchor = _legacy_store(tmp_path)
    original_anchor = anchor.read()

    cp.write_text("{not valid json!!!", encoding="utf-8")

    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)

    assert _legacy_columns(db) == {
        "stream_id", "sequence", "evidence_id", "capture_id",
        "content_hash", "payload_sha256", "capture_timestamp",
        "broker_trade_date", "validation_timestamp",
    }
    assert anchor.read() == original_anchor


def test_missing_anchor_state_rejected(tmp_path):
    """An anchor whose read() returns None must fail closed."""
    db, cp, _ = _legacy_store(tmp_path)

    class EmptyAnchor:
        def read(self):
            return None
        def initialize(self, digest):
            return True
        def advance(self, expected_generation, expected_sha256, new_sha256):
            return True

    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=EmptyAnchor())

    assert _legacy_columns(db) == {
        "stream_id", "sequence", "evidence_id", "capture_id",
        "content_hash", "payload_sha256", "capture_timestamp",
        "broker_trade_date", "validation_timestamp",
    }


def _legacy_columns(db):
    conn = sqlite3.connect(str(db))
    try:
        return {row[1] for row in conn.execute("PRAGMA table_info(records)").fetchall()}
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# F-03: crash-safe migration (deterministic fault injection)
# ---------------------------------------------------------------------------

_CRASH_POINTS = [
    "before_legacy_verify",
    "after_legacy_verify",
    "before_schema_change",
    "after_schema_change_before_commit",
    "after_db_commit_before_checkpoint",
    "after_checkpoint_before_anchor",
    "after_anchor_before_complete",
]


class CrashingStore(ReplayStore):
    """ReplayStore subclass that crashes _fault at a configurable point."""

    def __init__(self, db_path, checkpoint_path=None, *, anchor, crash_point=None):
        self._crash_point = crash_point
        super().__init__(db_path, checkpoint_path, anchor=anchor)

    def _fault(self, point):
        if point == self._crash_point:
            raise RuntimeError("simulated crash at %s" % point)


@pytest.mark.parametrize("crash_point", _CRASH_POINTS)
def test_crash_injection_fails_closed_on_reopen(tmp_path, crash_point):
    """Crash at any migration stage must leave the store fail-closed on reopen.

    The store is never left accepting unverified data: a fresh ReplayStore
    open after a simulated crash either resumes a provably valid migration
    or raises RecoveryRequired. The checkpoint and anchor are never silently
    reset, and historical provenance is never fabricated.
    """
    db, cp, anchor = _legacy_store(tmp_path)
    original_checkpoint = cp.read_bytes()
    pre_crash_anchor = anchor.read()

    # Simulate a crash at the given point.
    try:
        CrashingStore(db, cp, anchor=anchor, crash_point=crash_point)
    except RuntimeError:
        pass  # expected: simulated crash

    # Reopen with a fresh store (simulating process restart).
    store = None
    try:
        store = ReplayStore(db, cp, anchor=anchor)
    except Exception:
        pass  # fail-closed on reopen is acceptable

    # The store must never accept unverified/tampered data.
    if store is not None:
        hwm = store.high_watermark("broker|server|account|-|-|account_snapshot")
        assert hwm is not None and hwm >= 0

    # Anchor must not have been silently reset or zeroed.
    post_anchor = anchor.read()
    assert post_anchor.generation >= pre_crash_anchor.generation
    assert post_anchor.database_sha256 != "0" * 64

    # Checkpoint must not have been silently emptied or zeroed.
    if cp.is_file():
        content = cp.read_text(encoding="utf-8").strip()
        assert content, "checkpoint must not be emptied"
        obj = json.loads(content)
        assert obj.get("database_sha256") != "0" * 64, "checkpoint digest must not be zeroed"

    # Historical provenance: if columns exist, legacy rows must be NULL.
    cols = _legacy_columns(db)
    if {"clock_source_id", "clock_sample_id", "clock_uncertainty_ms"} <= cols:
        conn = sqlite3.connect(str(db))
        try:
            row = conn.execute(
                "SELECT clock_source_id, clock_sample_id, clock_uncertainty_ms "
                "FROM records WHERE evidence_id = 'ev-legacy'"
            ).fetchone()
        finally:
            conn.close()
        assert row == (None, None, None), "historical provenance must be NULL, never fabricated"


@pytest.mark.parametrize("crash_point", _CRASH_POINTS)
def test_crash_injection_does_not_accept_tampered_db(tmp_path, crash_point):
    """Even after a crash, a tampered legacy DB must remain rejected."""
    db, cp, anchor = _legacy_store(tmp_path)
    original_checkpoint = cp.read_bytes()
    original_anchor = anchor.read()

    # Tamper the database first.
    conn = sqlite3.connect(str(db))
    try:
        conn.execute(
            "UPDATE records SET evidence_id = 'ev-tampered' WHERE evidence_id = 'ev-legacy'"
        )
        conn.commit()
    finally:
        conn.close()

    try:
        CrashingStore(db, cp, anchor=anchor, crash_point=crash_point)
    except (RuntimeError, RecoveryRequired):
        pass  # crash or immediate rejection, both expected

    # Reopen: must still reject the tampered database.
    try:
        ReplayStore(db, cp, anchor=anchor)
        pytest.fail("tampered database was accepted after crash")
    except RecoveryRequired:
        pass

    assert _legacy_columns(db) == {
        "stream_id", "sequence", "evidence_id", "capture_id",
        "content_hash", "payload_sha256", "capture_timestamp",
        "broker_trade_date", "validation_timestamp",
    }
    assert cp.read_bytes() == original_checkpoint
    assert anchor.read() == original_anchor


def test_migration_is_idempotent(tmp_path):
    """Reopening an already-migrated store must not re-migrate or reset state."""
    db, cp, anchor = _legacy_store(tmp_path)
    store1 = ReplayStore(db, cp, anchor=anchor)
    checkpoint_after_first = cp.read_bytes()
    anchor_after_first = anchor.read()

    # Reopen: migration should be a no-op (columns already present).
    store2 = ReplayStore(db, cp, anchor=anchor)

    # State must be unchanged.
    assert cp.read_bytes() == checkpoint_after_first
    assert anchor.read() == anchor_after_first
    conn = sqlite3.connect(str(db))
    try:
        row = conn.execute(
            "SELECT clock_source_id, clock_sample_id, clock_uncertainty_ms "
            "FROM records WHERE evidence_id = 'ev-legacy'"
        ).fetchone()
    finally:
        conn.close()
    assert row == (None, None, None)


def test_tampered_payload_sha256_rejected(tmp_path):
    """Tampering the payload_sha256 column changes the ledger digest and is
    rejected during migration (digest no longer matches checkpoint/anchor)."""
    db, cp, anchor = _legacy_store(tmp_path)
    original_checkpoint = cp.read_bytes()
    original_anchor = anchor.read()

    conn = sqlite3.connect(str(db))
    try:
        conn.execute(
            "UPDATE records SET payload_sha256 = 'dddd' WHERE payload_sha256 = 'bbbb'"
        )
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)

    assert _legacy_columns(db) == {
        "stream_id", "sequence", "evidence_id", "capture_id",
        "content_hash", "payload_sha256", "capture_timestamp",
        "broker_trade_date", "validation_timestamp",
    }
    assert cp.read_bytes() == original_checkpoint
    assert anchor.read() == original_anchor


# ---------------------------------------------------------------------------
# Schema structure and constraint validation
# ---------------------------------------------------------------------------

def _schema_snapshot(db_path):
    """Return (tables, columns_by_table) for the store database."""
    conn = sqlite3.connect(str(db_path))
    try:
        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        columns = {}
        for table in ("records", "recovery_state", "recovery_nonces"):
            if table in tables:
                columns[table] = {row[1] for row in conn.execute(
                    "PRAGMA table_info(%s)" % table).fetchall()}
            else:
                columns[table] = set()
    finally:
        conn.close()
    return tables, columns


def _assert_valid_schema(db_path):
    """Assert the store has the expected schema structure.

    records may legitimately carry the 3 clock-provenance columns after
    migration, so we check those as a subset; recovery_state and
    recovery_nonces are not altered by migration and are checked exactly.
    """
    tables, columns = _schema_snapshot(db_path)
    required_tables = {"records", "recovery_state", "recovery_nonces"}
    assert required_tables <= tables, "missing tables: %s" % (
        required_tables - tables,)
    legacy_records = {
        "stream_id", "sequence", "evidence_id", "capture_id",
        "content_hash", "payload_sha256", "capture_timestamp",
        "broker_trade_date", "validation_timestamp",
    }
    assert legacy_records <= columns["records"], (
        "unexpected records columns: %s" % columns["records"])
    assert columns["recovery_state"] == {
        "singleton", "state", "generation", "proof_sha256",
        "proof_highwater", "transition_id",
    }
    assert columns["recovery_nonces"] == {
        "nonce", "permit_id", "transition_id",
    }


def test_records_schema_structure_and_constraints(tmp_path):
    """The legacy records table has the expected columns and constraints."""
    db, cp, anchor = _legacy_store(tmp_path)
    store = ReplayStore(db, cp, anchor=anchor)
    assert store.high_watermark(
        "broker|server|account|-|-|account_snapshot") == 1

    conn = sqlite3.connect(str(db))
    try:
        notnull = {row[1] for row in conn.execute(
            "PRAGMA table_info(records)").fetchall() if row[3] == 1}
        uniques = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' "
            "AND name='records'").fetchone()[0]
    finally:
        conn.close()
    assert {"stream_id", "sequence", "evidence_id", "capture_id",
            "content_hash", "payload_sha256", "capture_timestamp",
            "broker_trade_date", "validation_timestamp"} <= notnull
    assert "UNIQUE" in uniques.upper()


def test_recovery_state_and_nonces_schema(tmp_path):
    """recovery_state and recovery_nonces have the expected structure."""
    db, cp, anchor = _legacy_store(tmp_path)
    ReplayStore(db, cp, anchor=anchor)
    _assert_valid_schema(db)

    conn = sqlite3.connect(str(db))
    try:
        sql_state = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' "
            "AND name='recovery_state'").fetchone()[0]
        sql_nonces = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' "
            "AND name='recovery_nonces'").fetchone()[0]
    finally:
        conn.close()
    assert "CHECK(SINGLETON=1)" in sql_state.upper()
    assert "UNIQUE" in sql_nonces.upper() and "PRIMARY KEY" in sql_nonces.upper()


def test_schema_missing_column_rejected(tmp_path):
    """A records table missing a required column is refused (fail closed)."""
    db, cp, anchor = _legacy_store(tmp_path)
    original_checkpoint = cp.read_bytes()
    original_anchor = anchor.read()

    conn = sqlite3.connect(str(db))
    try:
        conn.execute(
            "ALTER TABLE records DROP COLUMN payload_sha256")
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)

    assert cp.read_bytes() == original_checkpoint
    assert anchor.read() == original_anchor


def test_schema_missing_table_rejected(tmp_path):
    """A store missing a required table is refused (fail closed)."""
    db, cp, anchor = _legacy_store(tmp_path)
    original_checkpoint = cp.read_bytes()
    original_anchor = anchor.read()

    conn = sqlite3.connect(str(db))
    try:
        conn.execute("DROP TABLE recovery_nonces")
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)

    assert cp.read_bytes() == original_checkpoint
    assert anchor.read() == original_anchor


def test_schema_partial_records_table_rejected(tmp_path):
    """A records table with unexpected/partial columns is refused (fail closed)."""
    db, cp, anchor = _legacy_store(tmp_path)
    original_checkpoint = cp.read_bytes()
    original_anchor = anchor.read()

    conn = sqlite3.connect(str(db))
    try:
        conn.execute(
            "ALTER TABLE records ADD COLUMN extra_column TEXT")
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)

    assert cp.read_bytes() == original_checkpoint
    assert anchor.read() == original_anchor

# ---------------------------------------------------------------------------
# Detailed schema verification: column types, constraints, indexes
# ---------------------------------------------------------------------------

def _column_details(db_path, table):
    """Return list of (cid, name, type, notnull, dflt_value, pk) from PRAGMA table_info."""
    conn = sqlite3.connect(str(db_path))
    try:
        return conn.execute("PRAGMA table_info(%s)" % table).fetchall()
    finally:
        conn.close()


def _unique_constraint_column_sets(db_path, table):
    """Return list of frozensets of column names, one per UNIQUE constraint."""
    conn = sqlite3.connect(str(db_path))
    try:
        indexes = conn.execute(
            "PRAGMA index_list(%s)" % table
        ).fetchall()
        result = []
        for idx_row in indexes:
            idx_name = idx_row[1]
            is_unique = idx_row[2]
            if not is_unique:
                continue
            cols = [row[2] for row in conn.execute(
                "PRAGMA index_info(%s)" % idx_name).fetchall()]
            result.append(frozenset(cols))
        return result
    finally:
        conn.close()


def _check_constraints(db_path, table):
    """Return list of CHECK clause expressions found in the table's CREATE SQL."""
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
            (table,),
        ).fetchone()
    finally:
        conn.close()
    if not row:
        return []
    sql = row[0] or ""
    import re
    return re.findall(r"CHECK\s*\(([^)]+)\)", sql, flags=re.IGNORECASE)


def test_records_column_types_and_nullability(tmp_path):
    """Migrated records table: correct types and NOT NULL on legacy columns."""
    db, cp, anchor = _legacy_store(tmp_path)
    ReplayStore(db, cp, anchor=anchor)

    cols = {row[1]: row for row in _column_details(db, "records")}

    for col_name in ("stream_id", "evidence_id", "capture_id",
                     "content_hash", "payload_sha256", "capture_timestamp",
                     "broker_trade_date", "validation_timestamp"):
        assert col_name in cols, "missing column %s" % col_name
        assert cols[col_name][2].upper() == "TEXT", (
            "%s should be TEXT, got %s" % (col_name, cols[col_name][2]))
        assert cols[col_name][3] == 1, "%s should be NOT NULL" % col_name

    assert cols["sequence"][2].upper() == "INTEGER", (
        "sequence should be INTEGER, got %s" % cols["sequence"][2])
    assert cols["sequence"][3] == 1, "sequence should be NOT NULL"

    for col_name in ("clock_source_id", "clock_sample_id"):
        assert col_name in cols, "missing provenance column %s" % col_name
        assert cols[col_name][2].upper() == "TEXT"
        assert cols[col_name][3] == 0, "%s should be nullable" % col_name
    assert cols["clock_uncertainty_ms"][2].upper() == "REAL"
    assert cols["clock_uncertainty_ms"][3] == 0


def test_records_unique_constraints_exact_columns(tmp_path):
    """records UNIQUE constraints cover exactly the expected column sets."""
    db, cp, anchor = _legacy_store(tmp_path)
    ReplayStore(db, cp, anchor=anchor)

    uniques = _unique_constraint_column_sets(db, "records")
    expected = {
        frozenset({"stream_id", "sequence"}),
        frozenset({"stream_id", "evidence_id"}),
        frozenset({"stream_id", "capture_id"}),
    }
    assert set(uniques) == expected, (
        "UNIQUE constraint column sets mismatch: %s" % uniques)


def test_recovery_state_column_types_and_constraints(tmp_path):
    """recovery_state: correct types, PK, NOT NULL, CHECK(singleton=1)."""
    db, cp, anchor = _legacy_store(tmp_path)
    ReplayStore(db, cp, anchor=anchor)

    cols = {row[1]: row for row in _column_details(db, "recovery_state")}

    assert cols["singleton"][2].upper() == "INTEGER"
    assert cols["singleton"][3] == 0  # NOT NULL is implicit via PRIMARY KEY
    assert cols["singleton"][5] == 1  # pk = 1

    assert cols["state"][2].upper() == "TEXT"
    assert cols["state"][3] == 1

    assert cols["generation"][2].upper() == "INTEGER"
    assert cols["generation"][3] == 1

    assert cols["proof_sha256"][2].upper() == "TEXT"
    assert cols["proof_sha256"][3] == 0

    assert cols["proof_highwater"][2].upper() == "INTEGER"
    assert cols["proof_highwater"][3] == 1

    assert cols["transition_id"][2].upper() == "TEXT"
    assert cols["transition_id"][3] == 0

    checks = _check_constraints(db, "recovery_state")
    assert any("singleton=1" in c.replace(" ", "") for c in checks), (
        "missing CHECK(singleton=1): %s" % checks)


def test_recovery_nonces_column_types_and_constraints(tmp_path):
    """recovery_nonces: correct types, PK on nonce, UNIQUE on permit_id, NOT NULL."""
    db, cp, anchor = _legacy_store(tmp_path)
    ReplayStore(db, cp, anchor=anchor)

    cols = {row[1]: row for row in _column_details(db, "recovery_nonces")}

    assert cols["nonce"][2].upper() == "TEXT"
    assert cols["nonce"][3] == 0  # NOT NULL is implicit via PRIMARY KEY
    assert cols["nonce"][5] == 1  # pk = 1

    assert cols["permit_id"][2].upper() == "TEXT"
    assert cols["permit_id"][3] == 1

    assert cols["transition_id"][2].upper() == "TEXT"
    assert cols["transition_id"][3] == 1

    uniques = _unique_constraint_column_sets(db, "recovery_nonces")
    assert frozenset({"permit_id"}) in uniques, (
        "missing UNIQUE(permit_id): %s" % uniques)


def test_required_tables_present(tmp_path):
    """All three required tables exist after migration."""
    db, cp, anchor = _legacy_store(tmp_path)
    ReplayStore(db, cp, anchor=anchor)

    conn = sqlite3.connect(str(db))
    try:
        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    finally:
        conn.close()
    assert {"records", "recovery_state", "recovery_nonces"} <= tables


# ---------------------------------------------------------------------------
# Negative schema tests: malformed schemas must be rejected (fail closed)
# ---------------------------------------------------------------------------

def _build_schema_variant_store(tmp_path, records_ddl_override=None,
                                recovery_state_ddl_override=None,
                                recovery_nonces_ddl_override=None):
    """Build a legacy store with custom DDL for one or more tables."""
    db = tmp_path / "variant.sqlite"
    cp = tmp_path / "variant.checkpoint.json"
    anchor = MemoryAnchor()

    records_ddl = records_ddl_override or """
      CREATE TABLE records(
        stream_id TEXT NOT NULL, sequence INTEGER NOT NULL,
        evidence_id TEXT NOT NULL, capture_id TEXT NOT NULL,
        content_hash TEXT NOT NULL, payload_sha256 TEXT NOT NULL, capture_timestamp TEXT NOT NULL,
        broker_trade_date TEXT NOT NULL, validation_timestamp TEXT NOT NULL,
        UNIQUE(stream_id, sequence), UNIQUE(stream_id, evidence_id),
        UNIQUE(stream_id, capture_id));
    """
    recovery_state_ddl = recovery_state_ddl_override or """
      CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(singleton=1), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
    """
    recovery_nonces_ddl = recovery_nonces_ddl_override or """
      CREATE TABLE recovery_nonces(nonce TEXT PRIMARY KEY, permit_id TEXT UNIQUE NOT NULL, transition_id TEXT NOT NULL);
    """

    conn = sqlite3.connect(str(db))
    try:
        conn.executescript("""
          PRAGMA journal_mode=WAL;
          PRAGMA synchronous=FULL;
          %s
          %s
          %s
          INSERT INTO recovery_state VALUES(1,'READY',0,NULL,0,NULL);
          INSERT INTO records VALUES('broker|server|account|-|-|account_snapshot',1,'ev-legacy','cap-legacy',
            'aaaa','bbbb','2026-01-05T12:00:00.000000Z','2026-01-05','2026-01-05T12:00:00.000000Z');
        """ % (records_ddl, recovery_state_ddl, recovery_nonces_ddl))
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
                       sort_keys=False).encode("ascii")
        ).hexdigest()
    finally:
        conn.close()

    cp.write_text(
        json.dumps({"schema_version": "1", "database_sha256": digest}, sort_keys=True,
                   separators=(",", ":")) + "\n", encoding="utf-8")
    assert anchor.initialize(digest)
    return db, cp, anchor


def test_schema_wrong_column_type_rejected(tmp_path):
    """records with sequence as TEXT instead of INTEGER must fail closed.

    Production fix: _verify_legacy_schema() now validates column types, so
    wrong column types are rejected before migration.
    """
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        records_ddl_override="""
          CREATE TABLE records(
            stream_id TEXT NOT NULL, sequence TEXT NOT NULL,
            evidence_id TEXT NOT NULL, capture_id TEXT NOT NULL,
            content_hash TEXT NOT NULL, payload_sha256 TEXT NOT NULL, capture_timestamp TEXT NOT NULL,
            broker_trade_date TEXT NOT NULL, validation_timestamp TEXT NOT NULL,
            UNIQUE(stream_id, sequence), UNIQUE(stream_id, evidence_id),
            UNIQUE(stream_id, capture_id));
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)
    # Schema and state must be unchanged.
    assert _legacy_columns(db) == {
        "stream_id", "sequence", "evidence_id", "capture_id",
        "content_hash", "payload_sha256", "capture_timestamp",
        "broker_trade_date", "validation_timestamp",
    }


def test_schema_missing_notnull_rejected(tmp_path):
    """records missing NOT NULL on stream_id must fail closed.

    Production fix: _verify_legacy_schema() now validates NOT NULL
    constraints, so missing NOT NULL is rejected before migration.
    """
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        records_ddl_override="""
          CREATE TABLE records(
            stream_id TEXT, sequence INTEGER NOT NULL,
            evidence_id TEXT NOT NULL, capture_id TEXT NOT NULL,
            content_hash TEXT NOT NULL, payload_sha256 TEXT NOT NULL, capture_timestamp TEXT NOT NULL,
            broker_trade_date TEXT NOT NULL, validation_timestamp TEXT NOT NULL,
            UNIQUE(stream_id, sequence), UNIQUE(stream_id, evidence_id),
            UNIQUE(stream_id, capture_id));
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)
    assert _legacy_columns(db) == {
        "stream_id", "sequence", "evidence_id", "capture_id",
        "content_hash", "payload_sha256", "capture_timestamp",
        "broker_trade_date", "validation_timestamp",
    }


def test_schema_missing_unique_rejected(tmp_path):
    """records missing UNIQUE(stream_id, evidence_id) must fail closed.

    Production fix: _verify_legacy_schema() now validates UNIQUE constraint
    column sets, so missing UNIQUE is rejected before migration.
    """
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        records_ddl_override="""
          CREATE TABLE records(
            stream_id TEXT NOT NULL, sequence INTEGER NOT NULL,
            evidence_id TEXT NOT NULL, capture_id TEXT NOT NULL,
            content_hash TEXT NOT NULL, payload_sha256 TEXT NOT NULL, capture_timestamp TEXT NOT NULL,
            broker_trade_date TEXT NOT NULL, validation_timestamp TEXT NOT NULL,
            UNIQUE(stream_id, sequence), UNIQUE(stream_id, capture_id));
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)
    assert _legacy_columns(db) == {
        "stream_id", "sequence", "evidence_id", "capture_id",
        "content_hash", "payload_sha256", "capture_timestamp",
        "broker_trade_date", "validation_timestamp",
    }


def test_schema_wrong_unique_columns_rejected(tmp_path):
    """records with UNIQUE on wrong columns must fail closed.

    Production fix: _verify_legacy_schema() now validates UNIQUE constraint
    target columns, so UNIQUE on wrong columns is rejected before migration.
    """
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        records_ddl_override="""
          CREATE TABLE records(
            stream_id TEXT NOT NULL, sequence INTEGER NOT NULL,
            evidence_id TEXT NOT NULL, capture_id TEXT NOT NULL,
            content_hash TEXT NOT NULL, payload_sha256 TEXT NOT NULL, capture_timestamp TEXT NOT NULL,
            broker_trade_date TEXT NOT NULL, validation_timestamp TEXT NOT NULL,
            UNIQUE(stream_id), UNIQUE(evidence_id),
            UNIQUE(stream_id, capture_id));
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)
    assert _legacy_columns(db) == {
        "stream_id", "sequence", "evidence_id", "capture_id",
        "content_hash", "payload_sha256", "capture_timestamp",
        "broker_trade_date", "validation_timestamp",
    }


def test_schema_missing_check_rejected(tmp_path):
    """recovery_state missing CHECK(singleton=1) must fail closed.

    Production fix: _verify_legacy_schema() now validates CHECK constraints,
    so missing CHECK is rejected before migration.
    """
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY, state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)

def test_schema_check_singleton_eq_1_accepted(tmp_path):
    """Valid CHECK(singleton = 1) must be accepted by migration."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(singleton = 1), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    # Valid CHECK constraint: migration proceeds.
    store = ReplayStore(db, cp, anchor=anchor)
    assert store.high_watermark(
        "broker|server|account|-|-|account_snapshot") == 1


def test_schema_check_weakened_or_rejected(tmp_path):
    """CHECK(singleton = 1 OR 1 = 1) is logically weakened and must fail closed.

    Substring matching would incorrectly accept this because it contains
    "singleton = 1". Semantic validation detects that singleton=2 is
    accepted by the weakened constraint, so migration is refused.
    """
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(singleton = 1 OR 1 = 1), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)
    # State must be unchanged.
    assert _legacy_columns(db) == {
        "stream_id", "sequence", "evidence_id", "capture_id",
        "content_hash", "payload_sha256", "capture_timestamp",
        "broker_trade_date", "validation_timestamp",
    }


def test_schema_check_weakened_in_rejected(tmp_path):
    """CHECK(singleton IN (1, 2)) is logically weakened and must fail closed.

    The constraint accepts singleton=2 which violates the expected
    semantics. Semantic validation rejects it.
    """
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(singleton IN (1, 2)), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)
    assert _legacy_columns(db) == {
        "stream_id", "sequence", "evidence_id", "capture_id",
        "content_hash", "payload_sha256", "capture_timestamp",
        "broker_trade_date", "validation_timestamp",
    }


def test_schema_check_weakened_always_true_rejected(tmp_path):
    """CHECK(1 = 1) accepts everything and must fail closed."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(1 = 1), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)
    assert _legacy_columns(db) == {
        "stream_id", "sequence", "evidence_id", "capture_id",
        "content_hash", "payload_sha256", "capture_timestamp",
        "broker_trade_date", "validation_timestamp",
    }


# ---------------------------------------------------------------------------
# Problem C: State immutability for rejected migrations
# ---------------------------------------------------------------------------

def _capture_full_state(db, cp, anchor):
    """Capture complete state of database, checkpoint, and anchor."""
    import sqlite3
    conn = sqlite3.connect(str(db))
    try:
        db_bytes = Path(db).read_bytes()
        schema_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
        digest = hashlib.sha256(
            json.dumps([
                conn.execute(
                    "SELECT stream_id,sequence,evidence_id,capture_id,content_hash,payload_sha256,capture_timestamp,broker_trade_date,validation_timestamp FROM records ORDER BY stream_id,sequence"
                ).fetchall(),
                conn.execute(
                    "SELECT state,generation,proof_sha256,proof_highwater,transition_id FROM recovery_state WHERE singleton=1"
                ).fetchone(),
                conn.execute(
                    "SELECT nonce,permit_id,transition_id FROM recovery_nonces ORDER BY nonce"
                ).fetchall(),
            ], ensure_ascii=True, separators=(",", ":")).encode("ascii")
        ).hexdigest()
    finally:
        conn.close()
    cp_bytes = cp.read_bytes() if cp.is_file() else None
    anchor_state = anchor.read()
    return {
        "db_bytes": db_bytes,
        "schema_sql": schema_sql,
        "digest": digest,
        "checkpoint_bytes": cp_bytes,
        "anchor_generation": anchor_state.generation if anchor_state else None,
        "anchor_digest": anchor_state.database_sha256 if anchor_state else None,
    }


def test_rejected_migration_preserves_all_state(tmp_path):
    """A rejected malformed-schema migration must not mutate any state holder.

    Captures database, checkpoint, and anchor before migration, then verifies
    all are unchanged after a failed migration attempt.
    """
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(1 = 1), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    before = _capture_full_state(db, cp, anchor)

    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)

    after = _capture_full_state(db, cp, anchor)

    # Database bytes must be unchanged.
    assert after["db_bytes"] == before["db_bytes"], "database bytes changed"
    # Schema must be unchanged.
    assert after["schema_sql"] == before["schema_sql"], "schema changed"
    # Database digest must be unchanged.
    assert after["digest"] == before["digest"], "database digest changed"
    # Checkpoint bytes must be unchanged.
    assert after["checkpoint_bytes"] == before["checkpoint_bytes"], "checkpoint changed"
    # Anchor generation and digest must be unchanged.
    assert after["anchor_generation"] == before["anchor_generation"], "anchor generation changed"
    assert after["anchor_digest"] == before["anchor_digest"], "anchor digest changed"


def test_rejected_migration_wrong_type_preserves_all_state(tmp_path):
    """A rejected wrong-column-type migration must not mutate any state holder."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        records_ddl_override="""
          CREATE TABLE records(
            stream_id TEXT NOT NULL, sequence TEXT NOT NULL,
            evidence_id TEXT NOT NULL, capture_id TEXT NOT NULL,
            content_hash TEXT NOT NULL, payload_sha256 TEXT NOT NULL, capture_timestamp TEXT NOT NULL,
            broker_trade_date TEXT NOT NULL, validation_timestamp TEXT NOT NULL,
            UNIQUE(stream_id, sequence), UNIQUE(stream_id, evidence_id),
            UNIQUE(stream_id, capture_id));
        """)
    before = _capture_full_state(db, cp, anchor)

    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)

    after = _capture_full_state(db, cp, anchor)

    assert after["db_bytes"] == before["db_bytes"], "database bytes changed"
    assert after["schema_sql"] == before["schema_sql"], "schema changed"
    assert after["digest"] == before["digest"], "database digest changed"
    assert after["checkpoint_bytes"] == before["checkpoint_bytes"], "checkpoint changed"
    assert after["anchor_generation"] == before["anchor_generation"], "anchor generation changed"
    assert after["anchor_digest"] == before["anchor_digest"], "anchor digest changed"


# ---------------------------------------------------------------------------
# Review A: CHECK constraint semantic validation bypass
# ---------------------------------------------------------------------------
# These tests confirm that weakened CHECK constraints are rejected and only
# the authorized CHECK(singleton = 1) is accepted. The structural validator
# (not behavioral sampling) is used, so no finite set of inserted values
# can bypass it.

def test_check_constraint_singleton_eq_1_accepted(tmp_path):
    """Authentic CHECK(singleton = 1) must be accepted."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(singleton = 1), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    store = ReplayStore(db, cp, anchor=anchor)
    assert store.high_watermark("broker|server|account|-|-|account_snapshot") == 1


def test_check_constraint_quoted_identifier_accepted(tmp_path):
    """CHECK("singleton" = 1) with quoted identifier must be accepted (SQLite normalizes)."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK("singleton" = 1), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    store = ReplayStore(db, cp, anchor=anchor)
    assert store.high_watermark("broker|server|account|-|-|account_snapshot") == 1


def test_check_constraint_reversed_accepted(tmp_path):
    """CHECK(1 = singleton) with reversed operand order must be accepted."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(1 = singleton), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    store = ReplayStore(db, cp, anchor=anchor)
    assert store.high_watermark("broker|server|account|-|-|account_snapshot") == 1


def test_check_constraint_whitespace_case_accepted(tmp_path):
    """CHECK with extra whitespace and different case must be accepted."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(  singleton  =  1  ), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    store = ReplayStore(db, cp, anchor=anchor)
    assert store.high_watermark("broker|server|account|-|-|account_snapshot") == 1


def test_check_constraint_weakened_in_0_1_rejected(tmp_path):
    """CHECK(singleton IN (0, 1)) allows singleton=0 and must be rejected."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(singleton IN (0, 1)), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)


def test_check_constraint_weakened_in_1_2_rejected(tmp_path):
    """CHECK(singleton IN (1, 2)) allows singleton=2 and must be rejected."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(singleton IN (1, 2)), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)


def test_check_constraint_weakened_or_1_eq_1_rejected(tmp_path):
    """CHECK(singleton = 1 OR 1 = 1) is always true and must be rejected."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(singleton = 1 OR 1 = 1), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)


def test_check_constraint_weakened_neq_2_rejected(tmp_path):
    """CHECK(singleton != 2) allows singleton=0,3,... and must be rejected."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(singleton != 2), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)


def test_check_constraint_weakened_le_1_rejected(tmp_path):
    """CHECK(singleton <= 1) allows singleton=0,-1,... and must be rejected."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(singleton <= 1), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)


def test_check_constraint_weakened_eq_1_or_eq_0_rejected(tmp_path):
    """CHECK(singleton = 1 OR singleton = 0) allows singleton=0 and must be rejected."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(singleton = 1 OR singleton = 0), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)


def test_check_constraint_weakened_always_true_rejected(tmp_path):
    """CHECK(1 = 1) accepts everything and must be rejected."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(1 = 1), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)


def test_check_constraint_missing_rejected(tmp_path):
    """Missing CHECK constraint must be rejected."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY, state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)


def test_check_constraint_weakened_is_not_2_rejected(tmp_path):
    """CHECK(singleton IS NOT 2) allows singleton=0,3,... and must be rejected."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(singleton IS NOT 2), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)


def test_check_constraint_weakened_is_null_rejected(tmp_path):
    """CHECK(singleton = 1 OR singleton IS NULL) allows NULL singleton and must be rejected."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(singleton = 1 OR singleton IS NULL), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)


def test_check_constraint_multiple_check_rejected(tmp_path):
    """Multiple CHECK constraints must be rejected (non-canonical form)."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(singleton = 1) CHECK(singleton > 0), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)


# ---------------------------------------------------------------------------
# Review C: State immutability for rejected CHECK constraints
# ---------------------------------------------------------------------------

def test_rejected_check_constraint_preserves_all_state(tmp_path):
    """A rejected weakened CHECK constraint must not mutate any state holder."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(singleton != 2), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    before = _capture_full_state(db, cp, anchor)

    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)

    after = _capture_full_state(db, cp, anchor)

    assert after["db_bytes"] == before["db_bytes"], "database bytes changed"
    assert after["schema_sql"] == before["schema_sql"], "schema changed"
    assert after["digest"] == before["digest"], "database digest changed"
    assert after["checkpoint_bytes"] == before["checkpoint_bytes"], "checkpoint changed"
    assert after["anchor_generation"] == before["anchor_generation"], "anchor generation changed"
    assert after["anchor_digest"] == before["anchor_digest"], "anchor digest changed"


def test_rejected_missing_check_preserves_all_state(tmp_path):
    """A rejected missing-CHECK migration must not mutate any state holder."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY, state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    before = _capture_full_state(db, cp, anchor)

    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)

    after = _capture_full_state(db, cp, anchor)

    assert after["db_bytes"] == before["db_bytes"], "database bytes changed"
    assert after["schema_sql"] == before["schema_sql"], "schema changed"
    assert after["digest"] == before["digest"], "database digest changed"
    assert after["checkpoint_bytes"] == before["checkpoint_bytes"], "checkpoint changed"
    assert after["anchor_generation"] == before["anchor_generation"], "anchor generation changed"
    assert after["anchor_digest"] == before["anchor_digest"], "anchor digest changed"


# ---------------------------------------------------------------------------
# Work Order 006: CHECK constraint SQL parsing hardening
# ---------------------------------------------------------------------------
# These tests confirm that CHECK-like text inside SQL string literals,
# comments, and other non-constraint contexts is NOT mistaken for a real
# CHECK constraint. The SQL tokenizer tracks state (normal code,
# single-quoted string, double-quoted identifier, block comment, line
# comment) so only CHECK constraints in actual SQL code are recognized.


def test_check_constraint_in_default_string_rejected(tmp_path):
    """CHECK text inside a DEFAULT string literal must be rejected.

    The text "CHECK(singleton=1)" appears inside a string literal, not
    as an actual constraint. The tokenizer must skip it.
    """
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY DEFAULT 'CHECK(singleton=1)', state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)


def test_check_constraint_in_block_comment_rejected(tmp_path):
    """CHECK text inside a block comment must be rejected."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY /* CHECK(singleton=1) */, state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)


def test_check_constraint_in_line_comment_rejected(tmp_path):
    """CHECK text inside a line comment must be rejected."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(
            singleton INTEGER PRIMARY KEY, -- CHECK(singleton=1)
            state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)


def test_check_constraint_quoted_identifier_accepted(tmp_path):
    """CHECK("singleton" = 1) with quoted identifier must be accepted.

    SQLite stores quoted identifiers in CREATE TABLE SQL; the tokenizer
    recognizes them as identifiers (DOUBLE_QUOTE state), not as
    string literals, and the CHECK expression is still validated.
    """
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK("singleton" = 1), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    store = ReplayStore(db, cp, anchor=anchor)
    assert store.high_watermark("broker|server|account|-|-|account_snapshot") == 1


def test_check_constraint_whitespace_case_accepted(tmp_path):
    """CHECK with extra whitespace and mixed case must be accepted."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK(  SIngLeToN  =  1  ), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    store = ReplayStore(db, cp, anchor=anchor)
    assert store.high_watermark("broker|server|account|-|-|account_snapshot") == 1


def test_check_constraint_nested_parentheses_rejected(tmp_path):
    """CHECK with nested parentheses must be rejected (not canonical form)."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY CHECK((singleton = 1)), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)


def test_check_constraint_default_and_authentic_rejected(tmp_path):
    """A DEFAULT string containing CHECK text plus no real CHECK must be rejected.

    Even though the string literal contains "CHECK(singleton=1)", there is
    no actual CHECK constraint. The tokenizer must not match it.
    """
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY DEFAULT 'CHECK(singleton=1)' CHECK(1 = 1), state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)


# ---------------------------------------------------------------------------
# Work Order 006: State immutability for SQL parsing rejections
# ---------------------------------------------------------------------------

def test_check_in_default_string_preserves_all_state(tmp_path):
    """A rejected DEFAULT-string CHECK must not mutate any state holder."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY DEFAULT 'CHECK(singleton=1)', state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    before = _capture_full_state(db, cp, anchor)

    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)

    after = _capture_full_state(db, cp, anchor)

    assert after["db_bytes"] == before["db_bytes"], "database bytes changed"
    assert after["schema_sql"] == before["schema_sql"], "schema changed"
    assert after["digest"] == before["digest"], "database digest changed"
    assert after["checkpoint_bytes"] == before["checkpoint_bytes"], "checkpoint changed"
    assert after["anchor_generation"] == before["anchor_generation"], "anchor generation changed"
    assert after["anchor_digest"] == before["anchor_digest"], "anchor digest changed"


def test_check_in_block_comment_preserves_all_state(tmp_path):
    """A rejected block-comment CHECK must not mutate any state holder."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY /* CHECK(singleton=1) */, state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    before = _capture_full_state(db, cp, anchor)

    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)

    after = _capture_full_state(db, cp, anchor)

    assert after["db_bytes"] == before["db_bytes"], "database bytes changed"
    assert after["schema_sql"] == before["schema_sql"], "schema changed"
    assert after["digest"] == before["digest"], "database digest changed"
    assert after["checkpoint_bytes"] == before["checkpoint_bytes"], "checkpoint changed"
    assert after["anchor_generation"] == before["anchor_generation"], "anchor generation changed"
    assert after["anchor_digest"] == before["anchor_digest"], "anchor digest changed"


def test_check_in_line_comment_preserves_all_state(tmp_path):
    """A rejected line-comment CHECK must not mutate any state holder."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(
            singleton INTEGER PRIMARY KEY, -- CHECK(singleton=1)
            state TEXT NOT NULL, generation INTEGER NOT NULL, proof_sha256 TEXT, proof_highwater INTEGER NOT NULL, transition_id TEXT);
        """)
    before = _capture_full_state(db, cp, anchor)

    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)

    after = _capture_full_state(db, cp, anchor)

    assert after["db_bytes"] == before["db_bytes"], "database bytes changed"
    assert after["schema_sql"] == before["schema_sql"], "schema changed"
    assert after["digest"] == before["digest"], "database digest changed"
    assert after["checkpoint_bytes"] == before["checkpoint_bytes"], "checkpoint changed"
    assert after["anchor_generation"] == before["anchor_generation"], "anchor generation changed"
    assert after["anchor_digest"] == before["anchor_digest"], "anchor digest changed"


# ---------------------------------------------------------------------------
# Work Order 007: SQLite identifier-quoting bypass hardening
# ---------------------------------------------------------------------------
# These tests confirm that CHECK-like text inside backtick-quoted and
# bracket-quoted identifiers is NOT mistaken for a real CHECK constraint.
# The SQL scanner tracks state through backtick-quoted identifiers
# (`` `identifier` ``) and bracket-quoted identifiers ([identifier]),
# so CHECK text appearing inside such quoted names is ignored.


def test_check_constraint_backtick_quoted_fake_name_rejected(tmp_path):
    """CHECK text inside a backtick-quoted constraint name must be rejected.

    The text "CHECK(singleton=1)" appears inside a backtick-quoted
    constraint name, not as an actual CHECK constraint. The tokenizer
    must skip it.
    """
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY,
            state TEXT NOT NULL, generation INTEGER NOT NULL,
            proof_sha256 TEXT, proof_highwater INTEGER NOT NULL,
            transition_id TEXT,
            CONSTRAINT `CHECK(singleton=1)` UNIQUE(state));
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)


def test_check_constraint_bracket_quoted_fake_name_rejected(tmp_path):
    """CHECK text inside a bracket-quoted constraint name must be rejected.

    The text "CHECK(singleton=1)" appears inside a bracket-quoted
    constraint name, not as an actual CHECK constraint. The tokenizer
    must skip it.
    """
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY,
            state TEXT NOT NULL, generation INTEGER NOT NULL,
            proof_sha256 TEXT, proof_highwater INTEGER NOT NULL,
            transition_id TEXT,
            CONSTRAINT [CHECK(singleton=1)] UNIQUE(state));
        """)
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)


def test_check_constraint_backtick_quoted_real_check_accepted(tmp_path):
    """Real CHECK(singleton=1) plus backtick-quoted name must be accepted.

    When an actual CHECK constraint exists alongside a backtick-quoted
    identifier containing CHECK-like text, only the actual CHECK
    constraint is validated.
    """
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY
            CHECK(singleton = 1), state TEXT NOT NULL,
            generation INTEGER NOT NULL, proof_sha256 TEXT,
            proof_highwater INTEGER NOT NULL, transition_id TEXT,
            CONSTRAINT `CK_singleton` UNIQUE(state));
        """)
    store = ReplayStore(db, cp, anchor=anchor)
    assert store.high_watermark("broker|server|account|-|-|account_snapshot") == 1


def test_check_constraint_bracket_quoted_real_check_accepted(tmp_path):
    """Real CHECK(singleton=1) plus bracket-quoted name must be accepted.

    When an actual CHECK constraint exists alongside a bracket-quoted
    identifier containing CHECK-like text, only the actual CHECK
    constraint is validated.
    """
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY
            CHECK(singleton = 1), state TEXT NOT NULL,
            generation INTEGER NOT NULL, proof_sha256 TEXT,
            proof_highwater INTEGER NOT NULL, transition_id TEXT,
            CONSTRAINT [CK_singleton] UNIQUE(state));
        """)
    store = ReplayStore(db, cp, anchor=anchor)
    assert store.high_watermark("broker|server|account|-|-|account_snapshot") == 1


# ---------------------------------------------------------------------------
# Work Order 007: State immutability for SQL parsing rejections
# ---------------------------------------------------------------------------


def test_check_in_backtick_quoted_name_preserves_all_state(tmp_path):
    """A rejected backtick-quoted fake CHECK must not mutate any state holder."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY,
            state TEXT NOT NULL, generation INTEGER NOT NULL,
            proof_sha256 TEXT, proof_highwater INTEGER NOT NULL,
            transition_id TEXT,
            CONSTRAINT `CHECK(singleton=1)` UNIQUE(state));
        """)
    before = _capture_full_state(db, cp, anchor)

    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)

    after = _capture_full_state(db, cp, anchor)

    assert after["db_bytes"] == before["db_bytes"], "database bytes changed"
    assert after["schema_sql"] == before["schema_sql"], "schema changed"
    assert after["digest"] == before["digest"], "database digest changed"
    assert after["checkpoint_bytes"] == before["checkpoint_bytes"], "checkpoint changed"
    assert after["anchor_generation"] == before["anchor_generation"], "anchor generation changed"
    assert after["anchor_digest"] == before["anchor_digest"], "anchor digest changed"


def test_check_in_bracket_quoted_name_preserves_all_state(tmp_path):
    """A rejected bracket-quoted fake CHECK must not mutate any state holder."""
    db, cp, anchor = _build_schema_variant_store(
        tmp_path,
        recovery_state_ddl_override="""
          CREATE TABLE recovery_state(singleton INTEGER PRIMARY KEY,
            state TEXT NOT NULL, generation INTEGER NOT NULL,
            proof_sha256 TEXT, proof_highwater INTEGER NOT NULL,
            transition_id TEXT,
            CONSTRAINT [CHECK(singleton=1)] UNIQUE(state));
        """)
    before = _capture_full_state(db, cp, anchor)

    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)

    after = _capture_full_state(db, cp, anchor)

    assert after["db_bytes"] == before["db_bytes"], "database bytes changed"
    assert after["schema_sql"] == before["schema_sql"], "schema changed"
    assert after["digest"] == before["digest"], "database digest changed"
    assert after["checkpoint_bytes"] == before["checkpoint_bytes"], "checkpoint changed"
    assert after["anchor_generation"] == before["anchor_generation"], "anchor generation changed"
    assert after["anchor_digest"] == before["anchor_digest"], "anchor digest changed"
