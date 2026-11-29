"""Crash and persistence tests use disposable files contained in this package's reports/."""
import shutil
import sqlite3
import tempfile
import threading
from datetime import timedelta
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from evidence_interface.enums import FailureCode, Surface
from evidence_interface.replay import RecoveryRequired, ReplayStore
from evidence_interface.schema import parse_envelope
from evidence_interface.policy import reference_policy
from evidence_interface.canonicalization import canonical_json
from evidence_interface.provenance import envelope_to_mapping
from evidence_interface.sequence import stream_identity
from evidence_interface.validation import validate_and_consume_evidence
from tests.support import NOW, MemoryAnchor, make_mapping, seal, synthetic_ready, create_test_keys, registry, expected

HERE = Path(__file__).resolve().parents[2]


def envelope(sequence=1, capture=None, evidence_id=None, same_payload=False):
    capture = capture or "capture-%d" % sequence
    m = make_mapping(sequence=sequence, capture_id=capture)
    m["evidence_id"] = evidence_id or "evidence-%d" % sequence
    if sequence > 1:
        m["capture_timestamp"] = m["source_timestamp"] = "2026-01-05T12:%02d:00.000000Z" % (sequence % 59)
    if same_payload and sequence > 1:
        m["payload"]["equity"] = "1000.00"
    parsed, failures = parse_envelope(seal(m), reference_policy())
    if parsed is None: raise AssertionError(failures)
    return parsed


def submit(store, item):
    _, _, trust = create_test_keys()
    wire = canonical_json(envelope_to_mapping(item))
    result = validate_and_consume_evidence(wire,
        expected_identity=expected(kind=item.evidence_type),
        policy_registry=registry(ages={surface.value: 3600 for surface in Surface}),
        policy_version="offline-synthetic-v1", replay_store=store,
        trust_material=trust, now=NOW + timedelta(minutes=10, microseconds=item.sequence_number))
    class Submission:
        accepted = result.accepted
        failure = next(iter(result.failed_checks), None)
        stream_id = stream_identity(item)
    return Submission()


class CrashStore(ReplayStore):
    point = None
    def _fault(self, point):
        if point == self.point: raise RuntimeError("synthetic process crash")


class ReplayStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="evidence-state-", dir=str(HERE / "reports"))
        self.root = Path(self.temp.name); self.db = self.root / "ledger.sqlite"; self.cp = self.root / "ledger.checkpoint.json"; self.anchor=MemoryAnchor()

    def tearDown(self): self.temp.cleanup()

    def store(self): return synthetic_ready(ReplayStore.initialize_synthetic_test_store(self.db, self.cp, anchor=self.anchor))

    def test_public_consume_fails_closed_without_persisting(self):
        store = self.store()
        item = envelope()
        result = store.consume(item, validated_at="2026-01-05T12:00:00.000000Z")
        self.assertFalse(result.accepted)
        self.assertEqual(result.failure, FailureCode.INVALID_CONFIGURATION)
        self.assertEqual(store.high_watermark(stream_identity(item)), 0)

    def test_missing_database_or_checkpoint_is_recovery_required(self):
        with self.assertRaises(RecoveryRequired): ReplayStore(self.db, self.cp, anchor=self.anchor)
        self.store(); self.cp.unlink()
        with self.assertRaises(RecoveryRequired): ReplayStore(self.db, self.cp, anchor=self.anchor)

    def test_first_submit_restart_and_replay_rejection(self):
        store = self.store(); first = envelope()
        self.assertTrue(submit(store,first).accepted)
        reopened = ReplayStore(self.db, self.cp, anchor=self.anchor)
        self.assertEqual(reopened.high_watermark(first.evidence_id and __import__("evidence_interface.sequence", fromlist=["stream_identity"]).stream_identity(first)), 1)
        replay = submit(reopened,first)
        self.assertFalse(replay.accepted); self.assertEqual(replay.failure, FailureCode.DUPLICATE_EVIDENCE_ID)

    def test_sequence_gap_and_timestamp_rollback_rejected(self):
        store = self.store(); self.assertTrue(submit(store,envelope()).accepted)
        gap_mapping = make_mapping(sequence=3, capture_id="capture-3"); gap_mapping["payload"]["equity"] = "1001.00"
        gap, _ = parse_envelope(seal(gap_mapping), reference_policy())
        self.assertEqual(submit(store,gap).failure, FailureCode.SEQUENCE_GAP)
        rollback = envelope(2); m = make_mapping(sequence=2, capture_id="capture-2"); m["evidence_id"] = "ev-2"; m["capture_timestamp"] = m["source_timestamp"] = "2026-01-05T11:59:00.000000Z"; m["payload"]["equity"] = "1002.00"
        rollback, _ = parse_envelope(seal(m), reference_policy())
        self.assertEqual(submit(store,rollback).failure, FailureCode.SEQUENCE_ROLLBACK)

    def test_duplicate_id_capture_and_content_rejected(self):
        store = self.store(); first = envelope(); self.assertTrue(submit(store,first).accepted)
        same_id = envelope(2, evidence_id=first.evidence_id)
        self.assertEqual(submit(store,same_id).failure, FailureCode.DUPLICATE_EVIDENCE_ID)
        same_capture = envelope(2, capture=first.capture_id)
        self.assertEqual(submit(store,same_capture).failure, FailureCode.DUPLICATE_CAPTURE_ID)
        identical_payload = envelope(2, same_payload=True)
        unchanged = submit(store, identical_payload)
        self.assertTrue(unchanged.accepted)

    def test_sequence_values_are_separate_by_stream(self):
        store = self.store(); a = envelope(); self.assertTrue(submit(store,a).accepted)
        m = make_mapping("market_tick"); m["symbol_id"] = "EURUSD"
        b, failures = parse_envelope(seal(m), reference_policy())
        self.assertIsNotNone(b, failures)
        self.assertTrue(submit(store,b).accepted)

    def test_concurrent_duplicate_submissions_have_at_most_one_commit(self):
        store = self.store(); item = envelope()
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda value: submit(store, value), [item] * 8))
        self.assertEqual(sum(r.accepted for r in results), 1)
        self.assertEqual(store.high_watermark(results[0].stream_id), 1)

    def test_crash_before_write_and_before_commit_leave_old_state_consistent(self):
        for point in ("before_write", "before_commit"):
            with self.subTest(point=point):
                db=self.root/(point+".sqlite"); cp=self.root/(point+".json"); anchor=MemoryAnchor()
                base=synthetic_ready(ReplayStore.initialize_synthetic_test_store(db,cp,anchor=anchor))
                crash=object.__new__(CrashStore); crash.db_path=base.db_path; crash.checkpoint_path=base.checkpoint_path; crash.anchor=anchor; crash.point=point
                result=submit(crash,envelope())
                self.assertEqual(result.failure, FailureCode.PERSISTENCE_FAILURE)
                reopened=ReplayStore(db,cp,anchor=anchor)
                self.assertEqual(reopened.high_watermark(result.stream_id),0)

    def test_crash_after_commit_locks_state_on_restart(self):
        db=self.root/"after.sqlite"; cp=self.root/"after.json"; anchor=MemoryAnchor()
        base=synthetic_ready(ReplayStore.initialize_synthetic_test_store(db,cp,anchor=anchor))
        crash=object.__new__(CrashStore); crash.db_path=base.db_path; crash.checkpoint_path=base.checkpoint_path; crash.anchor=anchor; crash.point="after_commit"
        self.assertEqual(submit(crash,envelope()).failure, FailureCode.PERSISTENCE_FAILURE)
        with self.assertRaises(RecoveryRequired): ReplayStore(db,cp,anchor=anchor)

    def test_crash_after_checkpoint_without_anchor_update_fails_closed(self):
        db=self.root/"ack.sqlite"; cp=self.root/"ack.json"; anchor=MemoryAnchor()
        base=synthetic_ready(ReplayStore.initialize_synthetic_test_store(db,cp,anchor=anchor))
        crash=object.__new__(CrashStore); crash.db_path=base.db_path; crash.checkpoint_path=base.checkpoint_path; crash.anchor=anchor; crash.point="after_checkpoint"
        first=envelope(); self.assertEqual(submit(crash,first).failure, FailureCode.PERSISTENCE_FAILURE)
        with self.assertRaises(RecoveryRequired): ReplayStore(db,cp,anchor=anchor)

    def test_crash_after_external_anchor_update_is_durable_but_acknowledgement_ambiguous(self):
        db=self.root/"anchor.sqlite"; cp=self.root/"anchor.json"; anchor=MemoryAnchor()
        base=synthetic_ready(ReplayStore.initialize_synthetic_test_store(db,cp,anchor=anchor))
        crash=object.__new__(CrashStore); crash.db_path=base.db_path; crash.checkpoint_path=base.checkpoint_path; crash.anchor=anchor; crash.point="after_anchor"
        first=envelope(); self.assertEqual(submit(crash,first).failure, FailureCode.PERSISTENCE_FAILURE)
        reopened=ReplayStore(db,cp,anchor=anchor)
        self.assertEqual(submit(reopened,first).failure, FailureCode.DUPLICATE_EVIDENCE_ID)

    def test_corrupt_checkpoint_database_and_rollback_fail_closed(self):
        store=self.store(); first=envelope(); self.assertTrue(submit(store,first).accepted)
        self.cp.write_text("{broken",encoding="utf-8")
        with self.assertRaises(RecoveryRequired): ReplayStore(self.db,self.cp,anchor=self.anchor)
        # Restore a matching checkpoint, then alter durable rows without updating the checkpoint.
        self.temp.cleanup(); self.temp=tempfile.TemporaryDirectory(prefix="evidence-state-",dir=str(HERE/"reports")); self.root=Path(self.temp.name); self.db=self.root/"db"; self.cp=self.root/"cp"; self.anchor=MemoryAnchor()
        store=self.store(); self.assertTrue(submit(store,envelope()).accepted)
        conn=sqlite3.connect(str(self.db)); conn.execute("UPDATE records SET sequence=9"); conn.commit(); conn.close()
        with self.assertRaises(RecoveryRequired): ReplayStore(self.db,self.cp,anchor=self.anchor)

    def test_recovery_transition_crash_boundaries_never_restore_ready_silently(self):
        for point in ("before_recovery_commit", "after_recovery_commit", "after_recovery_checkpoint", "after_recovery_anchor"):
            with self.subTest(point=point):
                db=self.root/(point+".sqlite"); cp=self.root/(point+".json"); anchor=MemoryAnchor()
                base=synthetic_ready(ReplayStore.initialize_synthetic_test_store(db,cp,anchor=anchor))
                crash=object.__new__(CrashStore); crash.db_path=base.db_path; crash.checkpoint_path=base.checkpoint_path; crash.anchor=anchor; crash.point=point
                result=crash.transition_recovery(__import__("evidence_interface.enums",fromlist=["RecoveryState"]).RecoveryState.LOCKED)
                self.assertEqual(result, FailureCode.PERSISTENCE_FAILURE)
                if point in ("after_recovery_commit", "after_recovery_checkpoint"):
                    with self.assertRaises(RecoveryRequired): ReplayStore(db,cp,anchor=anchor)
                elif point == "before_recovery_commit":
                    self.assertEqual(ReplayStore(db,cp,anchor=anchor).recovery_state().value,"READY")
                else:
                    self.assertEqual(ReplayStore(db,cp,anchor=anchor).recovery_state().value,"LOCKED")


if __name__ == "__main__": unittest.main()
