"""Subprocess driver for F-03 migration crash-injection tests.

Usage:
    python crash_driver.py <crash_point> <db_path> <checkpoint_path> <anchor_path>

Instantiates a CrashingStore (ReplayStore subclass that terminates the
process abruptly at the given _fault point via os._exit). The database,
checkpoint sidecar and file-backed anchor persist on disk so a subsequent
process can reopen them and verify crash-safety.

Exit codes:
    0   migration completed without hitting the crash point
    86  abrupt process termination at the configured crash point
        (expected hard crash; bypasses exception handling, finally blocks,
        normal connection cleanup, and graceful SQLite closure)
    1   clean fail-closed rejection of an unverified legacy store
    2   unexpected error
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# Make the package importable regardless of cwd.
ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT), str(ROOT / "evidence_interface")):
    if p not in sys.path:
        sys.path.insert(0, p)

from evidence_interface.anchor import AnchorState  # noqa: E402
from evidence_interface.replay import ReplayStore, RecoveryRequired  # noqa: E402
from tests.support import FileBackedAnchor  # noqa: E402

CRASH_POINTS = [
    "before_legacy_verify",
    "after_legacy_verify",
    "before_schema_change",
    "after_schema_change_before_commit",
    "after_db_commit_before_checkpoint",
    "after_checkpoint_before_anchor",
    "after_anchor_before_complete",
]

# Exit code for abrupt process termination at a crash point. os._exit(86)
# bypasses Python exception handling, finally blocks, and normal connection
# cleanup, simulating a real process crash (kill -9, power loss, etc.).
CRASH_EXIT_CODE = 86


class CrashingStore(ReplayStore):
    """ReplayStore that abruptly terminates at a configured _fault point."""

    def __init__(self, db_path, checkpoint_path=None, *, anchor,
                 crash_point=None):
        self._crash_point = crash_point
        super().__init__(db_path, checkpoint_path, anchor=anchor)

    def _fault(self, point):
        if point == self._crash_point:
            # Abrupt process termination: bypass Python exception handling,
            # finally blocks, and normal connection cleanup. Simulates a real
            # crash (kill -9, power loss, etc.).
            os._exit(CRASH_EXIT_CODE)


def main() -> int:
    if len(sys.argv) != 5:
        print("usage: crash_driver.py <crash_point> <db> <checkpoint> <anchor>",
              file=sys.stderr)
        return 2
    crash_point, db_path, cp_path, anchor_path = sys.argv[1:5]
    if crash_point not in CRASH_POINTS:
        print("unknown crash point: %s" % crash_point, file=sys.stderr)
        return 2

    anchor = FileBackedAnchor(anchor_path)
    try:
        CrashingStore(db_path, cp_path, anchor=anchor,
                      crash_point=crash_point)
        return 0
    except RecoveryRequired as exc:
        # Legacy verification failed before any mutation; clean fail-closed.
        print(str(exc), file=sys.stderr)
        return 1
    except Exception as exc:  # unexpected error
        print("UNEXPECTED: %r" % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
