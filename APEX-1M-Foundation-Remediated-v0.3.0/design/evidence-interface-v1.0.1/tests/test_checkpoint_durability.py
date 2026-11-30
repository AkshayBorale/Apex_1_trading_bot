"""Regression tests for production checkpoint durability (replay.py::_write_checkpoint).

Covers:
- Successful checkpoint write (all durability steps complete).
- Temporary-file write failure.
- File fsync() failure.
- Atomic replacement failure.
- Directory open failure.
- Directory fsync() failure after successful replacement.
- File descriptor cleanup on failures.
- Restart/recovery after directory fsync() failure.

Distinguishes between writes that failed before replacement and writes
whose replacement occurred but whose directory durability remains uncertain.
"""

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from evidence_interface.replay import (
    ReplayStore, RecoveryRequired, CheckpointDurabilityError)
from tests.support import MemoryAnchor, AnchorState

_orig_fsync = os.fsync


# ---------------------------------------------------------------------------
# Helper: build a store with a valid legacy state
# ---------------------------------------------------------------------------

def _build_store(tmp_path):
    """Build a legacy store and return (db, cp, anchor, store)."""
    db = tmp_path / "store.sqlite"
    cp = tmp_path / "store.checkpoint.json"
    anchor = MemoryAnchor()

    import sqlite3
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
        digest = __import__("hashlib").sha256(
            __import__("json").dumps([rows, state, nonces], ensure_ascii=True,
                                     separators=(",", ":")).encode("ascii")
        ).hexdigest()
    finally:
        conn.close()

    cp.write_text(
        __import__("json").dumps({"schema_version": "1", "database_sha256": digest},
                                 sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8")
    assert anchor.initialize(digest)
    store = ReplayStore(db, cp, anchor=anchor)
    return db, cp, anchor, store


# ---------------------------------------------------------------------------
# Successful checkpoint write
# ---------------------------------------------------------------------------

def test_checkpoint_successful_write(tmp_path):
    """All durability steps succeed: file fsync, replace, directory fsync."""
    db, cp, anchor, store = _build_store(tmp_path)
    before_cp = cp.read_bytes()
    before_anchor = anchor.read()

    new_digest = "c" * 64
    store._write_checkpoint(new_digest)

    # Checkpoint file has new content.
    after_cp = cp.read_bytes()
    assert after_cp != before_cp, "checkpoint should have been replaced"
    cp_obj = json.loads(after_cp.decode("utf-8"))
    assert cp_obj["database_sha256"] == new_digest

    # Anchor not touched by _write_checkpoint alone.
    assert anchor.read() == before_anchor


def test_checkpoint_file_is_visible_after_success(tmp_path):
    """The checkpoint file exists and is readable after a successful write."""
    db, cp, anchor, store = _build_store(tmp_path)
    store._write_checkpoint("d" * 64)
    assert cp.is_file()
    content = cp.read_text(encoding="utf-8").strip()
    assert content, "checkpoint must not be empty"
    obj = json.loads(content)
    assert obj["database_sha256"] == "d" * 64


# ---------------------------------------------------------------------------
# Temporary-file write failure
# ---------------------------------------------------------------------------

def test_checkpoint_temp_write_failure(tmp_path):
    """Failure to write the temporary checkpoint file raises an error.

    No replacement occurs: the original checkpoint is unchanged.
    """
    db, cp, anchor, store = _build_store(tmp_path)
    before_cp = cp.read_bytes()

    def failing_open(*args, **kwargs):
        raise OSError("temp file write failure")

    with patch("pathlib.Path.open", side_effect=failing_open):
        with pytest.raises(OSError):
            store._write_checkpoint("e" * 64)

    # Original checkpoint unchanged.
    assert cp.read_bytes() == before_cp


# ---------------------------------------------------------------------------
# File fsync failure
# ---------------------------------------------------------------------------

def test_checkpoint_file_fsync_failure(tmp_path):
    """File fsync failure before replacement raises an error.

    No replacement occurs: the original checkpoint is unchanged.
    """
    db, cp, anchor, store = _build_store(tmp_path)
    before_cp = cp.read_bytes()

    call_count = {"n": 0}

    def failing_fsync(fd):
        call_count["n"] += 1
        # Fail the file fsync (first call), not directory fsync.
        if call_count["n"] == 1:
            raise OSError("file fsync failure")
        _orig_fsync(fd)

    with patch("os.fsync", side_effect=failing_fsync):
        with pytest.raises(OSError):
            store._write_checkpoint("f" * 64)

    # Original checkpoint unchanged (replace never happened).
    assert cp.read_bytes() == before_cp


# ---------------------------------------------------------------------------
# Atomic replacement failure
# ---------------------------------------------------------------------------

def test_checkpoint_replace_failure(tmp_path):
    """os.replace() failure raises an error.

    No replacement occurs: the original checkpoint is unchanged.
    """
    db, cp, anchor, store = _build_store(tmp_path)
    before_cp = cp.read_bytes()

    with patch("os.replace", side_effect=OSError("replace failure")):
        with pytest.raises(OSError):
            store._write_checkpoint("g" * 64)

    # Original checkpoint unchanged.
    assert cp.read_bytes() == before_cp


# ---------------------------------------------------------------------------
# Directory open failure
# ---------------------------------------------------------------------------

def test_checkpoint_directory_open_failure(tmp_path):
    """Failure to open the parent directory for fsync raises an error.

    os.replace() has already occurred: the new checkpoint is visible, but
    directory durability is unconfirmed. Fail closed.
    """
    db, cp, anchor, store = _build_store(tmp_path)

    def failing_dir_open(path, flags):
        raise OSError("directory open failure")

    with patch("os.open", side_effect=failing_dir_open):
        with pytest.raises(CheckpointDurabilityError) as exc_info:
            store._write_checkpoint("h" * 64)

    assert exc_info.value.path == str(cp)
    assert exc_info.value.operation == "directory_fsync"
    assert isinstance(exc_info.value, RecoveryRequired)

    # The checkpoint file has been replaced (replace happened before open).
    after_cp = json.loads(cp.read_text(encoding="utf-8").strip())
    assert after_cp["database_sha256"] == "h" * 64


# ---------------------------------------------------------------------------
# Directory fsync failure after successful replacement
# ---------------------------------------------------------------------------

def test_checkpoint_directory_fsync_failure_after_replace(tmp_path):
    """Directory fsync fails after os.replace() completes.

    The checkpoint file is visible with new content, but durability is
    unconfirmed. Fail closed: CheckpointDurabilityError is raised.
    """
    db, cp, anchor, store = _build_store(tmp_path)
    before_cp = cp.read_bytes()
    before_anchor = anchor.read()

    call_count = {"n": 0}

    def failing_dir_fsync(fd):
        call_count["n"] += 1
        # First os.fsync call is for the temp file (succeeds).
        # Second is for the directory (fails).
        if call_count["n"] >= 2:
            raise OSError("directory fsync failure")
        _orig_fsync(fd)

    with patch("os.fsync", side_effect=failing_dir_fsync):
        with pytest.raises(CheckpointDurabilityError) as exc_info:
            store._write_checkpoint("i" * 64)

    assert exc_info.value.path == str(cp)
    assert exc_info.value.operation == "directory_fsync"
    assert isinstance(exc_info.value, RecoveryRequired)

    # The checkpoint file has been replaced (os.replace happened).
    after_cp = cp.read_bytes()
    assert after_cp != before_cp, "checkpoint should have been replaced"
    cp_obj = json.loads(after_cp.decode("utf-8"))
    assert cp_obj["database_sha256"] == "i" * 64

    # Anchor not touched.
    assert anchor.read() == before_anchor


# ---------------------------------------------------------------------------
# File descriptor cleanup on failures
# ---------------------------------------------------------------------------

def test_checkpoint_fd_cleanup_on_directory_fsync_failure(tmp_path):
    """No file descriptor leaks when directory fsync fails.

    Verifies that os.close is called even when os.fsync raises.
    """
    db, cp, anchor, store = _build_store(tmp_path)
    close_calls = {"n": 0}

    real_close = os.close

    def counting_close(fd):
        close_calls["n"] += 1
        real_close(fd)

    call_count = {"n": 0}

    def failing_dir_fsync(fd):
        call_count["n"] += 1
        if call_count["n"] >= 2:
            raise OSError("directory fsync failure")
        _orig_fsync(fd)

    with patch("os.close", side_effect=counting_close), \
         patch("os.fsync", side_effect=failing_dir_fsync):
        with pytest.raises(CheckpointDurabilityError):
            store._write_checkpoint("j" * 64)

    # At least one close call (for the directory fd opened before fsync).
    assert close_calls["n"] >= 1, "directory fd was not closed"


# ---------------------------------------------------------------------------
# Restart/recovery after directory fsync failure
# ---------------------------------------------------------------------------

def test_checkpoint_restart_after_directory_fsync_failure(tmp_path):
    """After a directory fsync failure, a fresh ReplayStore open detects
    the state and follows fail-closed recovery rules.

    The checkpoint file has been replaced. On reopen, _verify_existing()
    compares database digest with checkpoint and anchor digests. If they
    all match, the store opens successfully (the file is visible in the
    current process). The durability uncertainty only matters across
    power loss, which cannot be simulated here.
    """
    db, cp, anchor, store = _build_store(tmp_path)

    # First write: directory fsync fails after replace.
    call_count = {"n": 0}

    def failing_dir_fsync(fd):
        call_count["n"] += 1
        if call_count["n"] >= 2:
            raise OSError("directory fsync failure")
        _orig_fsync(fd)

    with patch("os.fsync", side_effect=failing_dir_fsync):
        with pytest.raises(CheckpointDurabilityError):
            store._write_checkpoint("k" * 64)

    # Checkpoint has new content (replace happened).
    cp_obj = json.loads(cp.read_text(encoding="utf-8").strip())
    assert cp_obj["database_sha256"] == "k" * 64

    # Reopen with a fresh store. The digest no longer matches (checkpoint
    # was updated but database and anchor were not), so _verify_existing()
    # fails closed with RecoveryRequired. This is the correct behavior:
    # an uncertain checkpoint state is not silently accepted.
    with pytest.raises(RecoveryRequired):
        ReplayStore(db, cp, anchor=anchor)


# ---------------------------------------------------------------------------
# Review B: Checkpoint durability and exception propagation
# ---------------------------------------------------------------------------
# These tests confirm that typed durability exceptions (CheckpointDurabilityError,
# AnchorDurabilityError) propagate through _advance_anchor without being wrapped
# in a generic RecoveryRequired, preserving failure context for callers.


def test_advance_anchor_preserves_anchor_durability_error(tmp_path):
    """_advance_anchor re-raises AnchorDurabilityError without wrapping.

    When the anchor's advance() raises AnchorDurabilityError (directory fsync
    failed after replace), the typed exception must propagate so callers can
    distinguish durability failures from generic anchor failures.
    """
    from tests.support import AnchorDurabilityError
    db, cp, anchor, store = _build_store(tmp_path)

    # Mock anchor.advance to raise AnchorDurabilityError
    original_advance = anchor.advance

    def raising_advance(expected_generation, expected_sha256, new_sha256):
        raise AnchorDurabilityError(
            "anchor directory fsync failed", path=str(cp), operation="directory_fsync")
    anchor.advance = raising_advance

    try:
        prior = AnchorState(0, "a" * 64)
        with pytest.raises(AnchorDurabilityError) as exc_info:
            store._advance_anchor(prior, "b" * 64)
        assert exc_info.value.operation == "directory_fsync"
        assert isinstance(exc_info.value, RecoveryRequired)
    finally:
        anchor.advance = original_advance


def test_advance_anchor_preserves_checkpoint_durability_error(tmp_path):
    """_advance_anchor re-raises CheckpointDurabilityError without wrapping.

    CheckpointDurabilityError is a subclass of RecoveryRequired and must
    propagate through _advance_anchor without being wrapped.
    """
    db, cp, anchor, store = _build_store(tmp_path)

    # Mock anchor.advance to raise CheckpointDurabilityError
    original_advance = anchor.advance

    def raising_advance(expected_generation, expected_sha256, new_sha256):
        raise CheckpointDurabilityError(
            "checkpoint directory fsync failed", path=str(cp), operation="directory_fsync")
    anchor.advance = raising_advance

    try:
        prior = AnchorState(0, "a" * 64)
        with pytest.raises(CheckpointDurabilityError) as exc_info:
            store._advance_anchor(prior, "b" * 64)
        assert exc_info.value.operation == "directory_fsync"
        assert isinstance(exc_info.value, RecoveryRequired)
    finally:
        anchor.advance = original_advance


def test_advance_anchor_wraps_generic_exception(tmp_path):
    """_advance_anchor wraps generic Exception as RecoveryRequired.

    An unexpected exception from anchor.advance() is wrapped in
    RecoveryRequired with exception chaining, preserving the original
    cause for debugging.
    """
    from tests.support import AnchorDurabilityError
    from evidence_interface.replay import CheckpointDurabilityError

    db, cp, anchor, store = _build_store(tmp_path)

    # Mock anchor.advance to raise a generic exception
    original_advance = anchor.advance

    def raising_advance(expected_generation, expected_sha256, new_sha256):
        raise ValueError("unexpected anchor error")
    anchor.advance = raising_advance

    try:
        prior = AnchorState(0, "a" * 64)
        with pytest.raises(RecoveryRequired) as exc_info:
            store._advance_anchor(prior, "b" * 64)
        assert "external anchor update failed" in str(exc_info.value)
        # Original exception is chained as the cause
        assert exc_info.value.__cause__ is not None
        assert isinstance(exc_info.value.__cause__, ValueError)
        # But it is NOT a typed durability exception
        assert not isinstance(exc_info.value, AnchorDurabilityError)
        assert not isinstance(exc_info.value, CheckpointDurabilityError)
    finally:
        anchor.advance = original_advance


def test_advance_anchor_no_false_success_on_durability_failure(tmp_path):
    """_advance_anchor never returns success when durability fails.

    Both AnchorDurabilityError and CheckpointDurabilityError cause
    _advance_anchor to fail, never returning success.
    """
    from tests.support import AnchorDurabilityError

    db, cp, anchor, store = _build_store(tmp_path)

    # Test AnchorDurabilityError
    original_advance = anchor.advance

    def raising_advance(expected_generation, expected_sha256, new_sha256):
        raise AnchorDurabilityError("durability failed", path=str(cp), operation="directory_fsync")
    anchor.advance = raising_advance

    try:
        prior = AnchorState(0, "a" * 64)
        raised = False
        try:
            store._advance_anchor(prior, "b" * 64)
        except (AnchorDurabilityError, CheckpointDurabilityError, RecoveryRequired):
            raised = True
        assert raised, "_advance_anchor should not return success on durability failure"
    finally:
        anchor.advance = original_advance

    # Test CheckpointDurabilityError
    def raising_advance2(expected_generation, expected_sha256, new_sha256):
        raise CheckpointDurabilityError("durability failed", path=str(cp), operation="directory_fsync")
    anchor.advance = raising_advance2

    try:
        prior = AnchorState(0, "a" * 64)
        raised = False
        try:
            store._advance_anchor(prior, "b" * 64)
        except (AnchorDurabilityError, CheckpointDurabilityError, RecoveryRequired):
            raised = True
        assert raised, "_advance_anchor should not return success on durability failure"
    finally:
        anchor.advance = original_advance


def test_checkpoint_durability_error_exception_chaining(tmp_path):
    """CheckpointDurabilityError preserves the original OSError as __cause__.

    When directory fsync fails with OSError, CheckpointDurabilityError
    chains it via 'from exc' so the root cause is preserved.
    """
    db, cp, anchor, store = _build_store(tmp_path)

    call_count = {"n": 0}

    def failing_dir_fsync(fd):
        call_count["n"] += 1
        if call_count["n"] >= 2:
            raise OSError("directory fsync failed")
        _orig_fsync(fd)

    with patch("os.fsync", side_effect=failing_dir_fsync):
        with pytest.raises(CheckpointDurabilityError) as exc_info:
            store._write_checkpoint("m" * 64)

    # Original OSError is chained as the cause
    assert exc_info.value.__cause__ is not None
    assert isinstance(exc_info.value.__cause__, OSError)
    assert "directory fsync failed" in str(exc_info.value.__cause__)
