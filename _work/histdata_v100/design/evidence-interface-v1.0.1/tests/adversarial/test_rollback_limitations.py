"""Evidence for the known local-anchor limit; this is a deliberate negative security finding."""
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from evidence_interface.replay import RecoveryRequired, ReplayStore
from tests.recovery.test_replay_store import envelope, submit, HERE
from tests.support import MemoryAnchor, synthetic_ready


class CoordinatedRollbackLimitationTests(unittest.TestCase):
    def test_restoring_database_and_sidecar_is_detected_by_separate_anchor(self):
        with tempfile.TemporaryDirectory(prefix="coordinated-rollback-", dir=str(HERE / "reports")) as td:
            root=Path(td); db=root/"state.sqlite"; cp=root/"state.json"
            anchor=MemoryAnchor(); store=synthetic_ready(ReplayStore.initialize_synthetic_test_store(db,cp,anchor=anchor))
            conn=sqlite3.connect(str(db)); conn.execute("PRAGMA wal_checkpoint(TRUNCATE)"); conn.close()
            old_db=root/"old.sqlite"; old_cp=root/"old.json"
            shutil.copy2(db,old_db); shutil.copy2(cp,old_cp)
            item=envelope()
            self.assertTrue(submit(store,item).accepted)
            conn=sqlite3.connect(str(db)); conn.execute("PRAGMA wal_checkpoint(TRUNCATE)"); conn.close()
            shutil.copy2(old_db,db); shutil.copy2(old_cp,cp)
            with self.assertRaises(RecoveryRequired): ReplayStore(db,cp,anchor=anchor)


if __name__ == "__main__": unittest.main()
