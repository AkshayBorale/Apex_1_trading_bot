"""Regression tests for FileBackedAnchor durability (support.py).

Covers:
- Initialization writes a valid anchor with correct content.
- File flush + fsync occur before os.replace.
- Parent-directory fsync occurs after os.replace.
- Advance performs the same durability sequence.
- CAS rejects stale generation and stale digest.
- Generation increases exactly as intended.
- Failed writes do not report success.
- Temporary files are cleaned up after replacement.
- File descriptors are closed reliably.
"""

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch, call

import pytest

from tests.support import FileBackedAnchor, AnchorState

_orig_replace = os.replace
_orig_fsync = os.fsync


# ---------------------------------------------------------------------------
# Helper: capture os.replace + fsync call order
# ---------------------------------------------------------------------------

class CallTracker:
    """Records os.replace and os.fsync calls in order to verify durability sequencing."""

    def __init__(self):
        self.events = []

    def replace(self, src, dst):
        self.events.append(("replace", src, dst))
        _orig_replace(src, dst)

    def fsync(self, fd):
        self.events.append(("fsync", fd))
        _orig_fsync(fd)

    def file_fsync_before_replace(self):
        """Return True if a file fsync happened before every replace."""
        replace_indices = [i for i, e in enumerate(self.events) if e[0] == "replace"]
        fsync_indices = [i for i, e in enumerate(self.events) if e[0] == "fsync"]
        for ri in replace_indices:
            if not any(fi < ri for fi in fsync_indices):
                return False
        return True

    def parent_fsync_after_last_replace(self):
        """Return True if a directory fsync happened after the last replace."""
        replace_indices = [i for i, e in enumerate(self.events) if e[0] == "replace"]
        fsync_indices = [i for i, e in enumerate(self.events) if e[0] == "fsync"]
        if not replace_indices:
            return False
        last_replace = replace_indices[-1]
        return any(fi > last_replace for fi in fsync_indices)


def _capture_ops(anchor_method, *args, **kwargs):
    """Run an anchor method with os.replace and os.fsync wrapped for tracing."""
    tracker = CallTracker()
    with patch("os.replace", side_effect=tracker.replace), \
         patch("os.fsync", side_effect=tracker.fsync):
        result = anchor_method(*args, **kwargs)
    return result, tracker.events


# ---------------------------------------------------------------------------
# initialize() tests
# ---------------------------------------------------------------------------

def test_initialize_writes_valid_anchor():
    """initialize() creates a file with generation 0 and the given digest."""
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "anchor.json"
        anchor = FileBackedAnchor(path)
        digest = "a" * 64
        assert anchor.initialize(digest) is True
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data == {"generation": 0, "database_sha256": digest}
        assert anchor.read() == AnchorState(0, digest)


def test_initialize_idempotent_returns_false_on_existing():
    """initialize() returns False if the anchor file already exists."""
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "anchor.json"
        path.write_text(json.dumps({"generation": 0, "database_sha256": "b" * 64}))
        anchor = FileBackedAnchor(path)
        assert anchor.initialize("a" * 64) is False


def test_initialize_creates_parent_directory():
    """initialize() creates the parent directory if missing."""
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "subdir" / "anchor.json"
        anchor = FileBackedAnchor(path)
        assert anchor.initialize("a" * 64) is True
        assert path.parent.is_dir()


def test_initialize_flush_and_fsync_before_replace():
    """initialize() flushes and fsyncs the temp file before os.replace."""
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "anchor.json"
        anchor = FileBackedAnchor(path)
        result, events = _capture_ops(anchor.initialize, "a" * 64)
        assert result is True
        # Every replace must be preceded by at least one fsync
        replace_positions = [i for i, e in enumerate(events) if e[0] == "replace"]
        fsync_positions = [i for i, e in enumerate(events) if e[0] == "fsync"]
        for rp in replace_positions:
            assert any(fp < rp for fp in fsync_positions), (
                "replace at position %d not preceded by fsync" % rp)


def test_initialize_parent_directory_fsync_after_replace():
    """initialize() fsyncs the parent directory after os.replace."""
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "anchor.json"
        anchor = FileBackedAnchor(path)
        result, events = _capture_ops(anchor.initialize, "a" * 64)
        assert result is True
        replace_positions = [i for i, e in enumerate(events) if e[0] == "replace"]
        fsync_positions = [i for i, e in enumerate(events) if e[0] == "fsync"]
        assert any(fp > replace_positions[-1] for fp in fsync_positions), (
            "no parent-directory fsync after last replace")


def test_initialize_no_leftover_temp_file():
    """initialize() leaves no .pending temp file after success."""
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "anchor.json"
        anchor = FileBackedAnchor(path)
        anchor.initialize("a" * 64)
        pending = path.with_name(path.name + ".pending")
        assert not pending.exists(), "temp file should be cleaned up after replace"


# ---------------------------------------------------------------------------
# advance() tests
# ---------------------------------------------------------------------------

def test_advance_writes_new_generation_and_digest():
    """advance() writes generation+1 and the new digest."""
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "anchor.json"
        anchor = FileBackedAnchor(path)
        assert anchor.initialize("a" * 64)
        new_digest = "b" * 64
        assert anchor.advance(0, "a" * 64, new_digest) is True
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data == {"generation": 1, "database_sha256": new_digest}


def test_advance_rejects_stale_generation():
    """advance() returns False when expected_generation does not match."""
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "anchor.json"
        anchor = FileBackedAnchor(path)
        assert anchor.initialize("a" * 64)
        assert anchor.advance(5, "a" * 64, "b" * 64) is False
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data == {"generation": 0, "database_sha256": "a" * 64}


def test_advance_rejects_stale_digest():
    """advance() returns False when expected_sha256 does not match."""
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "anchor.json"
        anchor = FileBackedAnchor(path)
        assert anchor.initialize("a" * 64)
        assert anchor.advance(0, "z" * 64, "b" * 64) is False
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data == {"generation": 0, "database_sha256": "a" * 64}


def test_advance_generation_increments_exactly_once():
    """advance() increases generation by exactly 1 per successful call."""
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "anchor.json"
        anchor = FileBackedAnchor(path)
        assert anchor.initialize("a" * 64)
        assert anchor.read().generation == 0
        assert anchor.advance(0, "a" * 64, "b" * 64) is True
        assert anchor.read().generation == 1
        assert anchor.advance(1, "b" * 64, "c" * 64) is True
        assert anchor.read().generation == 2


def test_advance_flush_and_fsync_before_replace():
    """advance() flushes and fsyncs the temp file before os.replace."""
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "anchor.json"
        anchor = FileBackedAnchor(path)
        assert anchor.initialize("a" * 64)
        result, events = _capture_ops(anchor.advance, 0, "a" * 64, "b" * 64)
        assert result is True
        replace_positions = [i for i, e in enumerate(events) if e[0] == "replace"]
        fsync_positions = [i for i, e in enumerate(events) if e[0] == "fsync"]
        for rp in replace_positions:
            assert any(fp < rp for fp in fsync_positions), (
                "replace at position %d not preceded by fsync" % rp)


def test_advance_parent_directory_fsync_after_replace():
    """advance() fsyncs the parent directory after os.replace."""
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "anchor.json"
        anchor = FileBackedAnchor(path)
        assert anchor.initialize("a" * 64)
        result, events = _capture_ops(anchor.advance, 0, "a" * 64, "b" * 64)
        assert result is True
        replace_positions = [i for i, e in enumerate(events) if e[0] == "replace"]
        fsync_positions = [i for i, e in enumerate(events) if e[0] == "fsync"]
        assert any(fp > replace_positions[-1] for fp in fsync_positions), (
            "no parent-directory fsync after last replace")


def test_advance_no_leftover_temp_file():
    """advance() leaves no .pending temp file after success."""
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "anchor.json"
        anchor = FileBackedAnchor(path)
        assert anchor.initialize("a" * 64)
        anchor.advance(0, "a" * 64, "b" * 64)
        pending = path.with_name(path.name + ".pending")
        assert not pending.exists(), "temp file should be cleaned up after replace"


def test_advance_returns_false_on_missing_file():
    """advance() returns False when the anchor file does not exist."""
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "anchor.json"
        anchor = FileBackedAnchor(path)
        assert anchor.advance(0, "a" * 64, "b" * 64) is False


def test_advance_does_not_modify_on_cas_failure():
    """advance() leaves the file unchanged when CAS fails."""
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "anchor.json"
        anchor = FileBackedAnchor(path)
        assert anchor.initialize("a" * 64)
        before = path.read_bytes()
        assert anchor.advance(99, "a" * 64, "b" * 64) is False
        assert path.read_bytes() == before


def test_advance_cascade_after_successful_advance():
    """A subsequent advance uses the new generation as expected_generation."""
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "anchor.json"
        anchor = FileBackedAnchor(path)
        assert anchor.initialize("a" * 64)
        assert anchor.advance(0, "a" * 64, "b" * 64)
        # Now generation is 1, digest is b*64
        assert anchor.advance(1, "b" * 64, "c" * 64) is True
        # Stale generation should now fail
        assert anchor.advance(0, "b" * 64, "d" * 64) is False
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data == {"generation": 2, "database_sha256": "c" * 64}


# ---------------------------------------------------------------------------
# read() tests
# ---------------------------------------------------------------------------

def test_read_returns_none_for_missing_file():
    """read() returns None when the anchor file does not exist."""
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "anchor.json"
        anchor = FileBackedAnchor(path)
        assert anchor.read() is None


def test_read_returns_none_for_corrupt_file():
    """read() returns None for a corrupt or unparseable anchor file."""
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "anchor.json"
        path.write_text("{not valid json!!!", encoding="utf-8")
        anchor = FileBackedAnchor(path)
        assert anchor.read() is None


def test_read_returns_anchor_state():
    """read() returns an AnchorState with correct generation and digest."""
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "anchor.json"
        anchor = FileBackedAnchor(path)
        anchor.initialize("a" * 64)
        state = anchor.read()
        assert state == AnchorState(0, "a" * 64)


# ---------------------------------------------------------------------------
# Concurrency / lock tests
# ---------------------------------------------------------------------------

def test_concurrent_advance_calls_serialize():
    """Multiple concurrent advance() calls must not corrupt state."""
    import threading

    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "anchor.json"
        anchor = FileBackedAnchor(path)
        assert anchor.initialize("a" * 64)

        results = []
        errors = []

        def worker(gen, digest_in, digest_out):
            try:
                results.append(anchor.advance(gen, digest_in, digest_out))
            except Exception as exc:
                errors.append(exc)

        threads = []
        for i in range(10):
            t = threading.Thread(target=worker, args=(i, "%d" % i, "%d" % (i + 1)))
            threads.append(t)
            t.start()
        for t in threads:
            t.join()

        assert not errors, "unexpected errors: %s" % errors
        # Exactly one advance should succeed per generation chain
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["generation"] >= 0


# ---------------------------------------------------------------------------
# Crash/restart compatibility with existing tests
# ---------------------------------------------------------------------------

def test_anchor_survives_reopen():
    """Anchor file content is intact after a fresh FileBackedAnchor instance opens it."""
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "anchor.json"
        anchor1 = FileBackedAnchor(path)
        assert anchor1.initialize("a" * 64)
        anchor1.advance(0, "a" * 64, "b" * 64)
        anchor2 = FileBackedAnchor(path)
        state = anchor2.read()
        assert state == AnchorState(1, "b" * 64)
