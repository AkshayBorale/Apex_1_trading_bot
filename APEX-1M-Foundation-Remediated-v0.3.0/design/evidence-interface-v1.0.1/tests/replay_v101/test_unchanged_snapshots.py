"""R-04: replay identity is distinct from repeated payload content."""
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime,timezone
from pathlib import Path

from evidence_interface.enums import FailureCode
from evidence_interface.replay import ReplayStore
from evidence_interface.validation import validate_and_consume_evidence
from evidence_interface.schema import parse_envelope
from evidence_interface.policy import reference_policy
from evidence_interface.sequence import stream_identity
from evidence_interface.canonicalization import canonical_json
from evidence_interface.hashing import content_digest
from tests.support import NOW,MemoryAnchor,create_test_keys,expected,make_mapping,registry,seal,synthetic_ready,set_test_clock
from tests.unit.test_completeness import finish

HERE=Path(__file__).resolve().parents[2]


def snapshot(sequence,capture,stamp="2026-01-05T12:00:00.000000Z",equity="1000.00",evidence_id=None):
    m=make_mapping(sequence=sequence,capture_id=capture)
    m["evidence_id"]=evidence_id or "snapshot-%d"%sequence
    m["capture_timestamp"]=m["source_timestamp"]=stamp
    m["query_window_start"]="2026-01-05T11:59:00.000000Z"
    m["query_window_end"]=stamp
    m["completion_metadata"]["query_window_start"]=m["query_window_start"]
    m["completion_metadata"]["query_window_end"]=stamp
    page=m["completion_metadata"]["pages"][0]
    page["covered_start"]=m["query_window_start"];page["covered_end"]=stamp
    m["payload"]["equity"]=equity
    return finish(m)


class UnchangedSnapshotReplayTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="r04-replay-")
        self.db=Path(self.temp.name)/"state.sqlite";self.cp=Path(self.temp.name)/"state.json";self.anchor=MemoryAnchor()
        self.store=synthetic_ready(ReplayStore.initialize_synthetic_test_store(self.db,self.cp,anchor=self.anchor))
        _,_,self.trust=create_test_keys()

    def tearDown(self): self.temp.cleanup()

    def consume(self,raw,capture,now):
        set_test_clock(now)
        return validate_and_consume_evidence(raw,expected_identity=expected("account_snapshot",capture=capture),
            policy_registry=registry(),policy_version="offline-synthetic-v1",replay_store=self.store,
            trust_material=self.trust)

    def persist_directly(self, raw, validated_at):
        """Exercise ReplayStore persistence without validation-layer masking."""
        envelope, failures = parse_envelope(raw, reference_policy())
        self.assertIsNotNone(envelope, failures)
        return self.store._persist_validated(envelope, validated_at=validated_at)

    def ledger_state(self, raw):
        envelope, failures = parse_envelope(raw, reference_policy())
        self.assertIsNotNone(envelope, failures)
        sid = stream_identity(envelope)
        with sqlite3.connect(self.db) as conn:
            count = conn.execute("SELECT COUNT(*) FROM records WHERE stream_id=?", (sid,)).fetchone()[0]
        return count, self.store.high_watermark(sid)

    def drop_record_unique_constraints_for_test(self):
        """Build a schema variant to prove application checks do not rely on UNIQUE."""
        with sqlite3.connect(self.db) as conn:
            conn.execute("ALTER TABLE records RENAME TO records_with_unique_constraints")
            conn.execute("""CREATE TABLE records(
                stream_id TEXT NOT NULL, sequence INTEGER NOT NULL,
                evidence_id TEXT NOT NULL, capture_id TEXT NOT NULL,
                content_hash TEXT NOT NULL, payload_sha256 TEXT NOT NULL,
                capture_timestamp TEXT NOT NULL, broker_trade_date TEXT NOT NULL,
                validation_timestamp TEXT NOT NULL,
                clock_source_id TEXT, clock_sample_id TEXT, clock_uncertainty_ms REAL)""")
            conn.execute("INSERT INTO records SELECT * FROM records_with_unique_constraints")
            conn.execute("DROP TABLE records_with_unique_constraints")
        # The ledger digest covers row data; no record content has changed.
        self.store._verify_existing()

    def test_application_duplicate_guards_stand_alone_without_sqlite_unique_constraints(self):
        first = snapshot(1, "capture-1")
        self.assertTrue(self.persist_directly(first, "2026-01-05T12:00:00.000000Z").accepted)
        self.drop_record_unique_constraints_for_test()

        duplicate_evidence = snapshot(2, "capture-2", "2026-01-05T12:00:02.000000Z",
                                      evidence_id="snapshot-1")
        result = self.persist_directly(duplicate_evidence, "2026-01-05T12:00:02.000000Z")
        self.assertEqual(result.failure, FailureCode.DUPLICATE_EVIDENCE_ID)
        self.assertEqual(self.ledger_state(first), (1, 1))

        duplicate_capture = snapshot(2, "capture-1", "2026-01-05T12:00:02.000000Z",
                                     evidence_id="snapshot-new")
        result = self.persist_directly(duplicate_capture, "2026-01-05T12:00:02.000000Z")
        self.assertEqual(result.failure, FailureCode.DUPLICATE_CAPTURE_ID)
        self.assertEqual(self.ledger_state(first), (1, 1))

    def test_sqlite_unique_constraints_reject_duplicate_rows_as_defense_in_depth(self):
        first = snapshot(1, "capture-1")
        self.assertTrue(self.persist_directly(first, "2026-01-05T12:00:00.000000Z").accepted)
        envelope, failures = parse_envelope(first, reference_policy())
        self.assertIsNotNone(envelope, failures)
        sid = stream_identity(envelope)
        with sqlite3.connect(self.db) as conn:
            row = conn.execute("SELECT * FROM records WHERE stream_id=? ", (sid,)).fetchone()
            duplicate_evidence = (sid, 2, row[2], "capture-new", row[4], row[5],
                                  "2026-01-05T12:00:02.000000Z", row[7],
                                  "2026-01-05T12:00:02.000000Z", None, None, None)
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO records VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", duplicate_evidence)
            duplicate_capture = (sid, 2, "evidence-new", row[3], row[4], row[5],
                                 "2026-01-05T12:00:02.000000Z", row[7],
                                 "2026-01-05T12:00:02.000000Z", None, None, None)
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO records VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", duplicate_capture)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM records WHERE stream_id=?", (sid,)).fetchone()[0], 1)

    def test_persistence_rejects_sequence_rollback(self):
        first = snapshot(1, "capture-1")
        self.assertTrue(self.persist_directly(first, "2026-01-05T12:00:00.000000Z").accepted)
        rollback = snapshot(1, "capture-2", "2026-01-05T12:00:02.000000Z",
                            evidence_id="snapshot-rollback")
        result = self.persist_directly(rollback, "2026-01-05T12:00:02.000000Z")
        self.assertEqual(result.failure, FailureCode.SEQUENCE_ROLLBACK)
        self.assertEqual(self.ledger_state(first), (1, 1))

    def test_persistence_rejects_non_monotonic_capture_timestamp(self):
        first = snapshot(1, "capture-1", "2026-01-05T12:00:02.000000Z")
        self.assertTrue(self.persist_directly(first, "2026-01-05T12:00:02.000000Z").accepted)
        stale = snapshot(2, "capture-2", "2026-01-05T12:00:01.000000Z",
                         evidence_id="snapshot-stale-capture")
        result = self.persist_directly(stale, "2026-01-05T12:00:03.000000Z")
        self.assertEqual(result.failure, FailureCode.SEQUENCE_ROLLBACK)
        self.assertEqual(self.ledger_state(first), (1, 1))

    def test_persistence_rejects_non_monotonic_validation_timestamp(self):
        first = snapshot(1, "capture-1", "2026-01-05T12:00:00.000000Z")
        self.assertTrue(self.persist_directly(first, "2026-01-05T12:00:02.000000Z").accepted)
        second = snapshot(2, "capture-2", "2026-01-05T12:00:03.000000Z")
        result = self.persist_directly(second, "2026-01-05T12:00:02.000000Z")
        self.assertEqual(result.failure, FailureCode.SEQUENCE_ROLLBACK)
        self.assertEqual(self.ledger_state(first), (1, 1))

    def test_persistence_requires_ready_recovery_state(self):
        first = snapshot(1, "capture-1")
        with self.store._connect() as conn:
            conn.execute("UPDATE recovery_state SET state='RECOVERY_REQUIRED' WHERE singleton=1")
        prior = self.anchor.read()
        digest = self.store._database_digest()
        self.store._write_checkpoint(digest)
        self.assertTrue(self.anchor.advance(prior.generation, prior.database_sha256, digest))
        result = self.persist_directly(first, "2026-01-05T12:00:00.000000Z")
        self.assertEqual(result.failure, FailureCode.RECOVERY_REQUIRED)
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM records").fetchone()[0], 0)

    def test_persistence_fails_closed_on_checkpoint_digest_mismatch(self):
        first = snapshot(1, "capture-1")
        self.cp.write_text(json.dumps({"schema_version": "1", "database_sha256": "0" * 64}))
        result = self.persist_directly(first, "2026-01-05T12:00:00.000000Z")
        self.assertEqual(result.failure, FailureCode.RECOVERY_REQUIRED)
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM records").fetchone()[0], 0)

    def test_persistence_fails_closed_when_anchor_advance_is_refused(self):
        first = snapshot(1, "capture-1")
        original = self.anchor
        class RefusingAdvanceAnchor:
            def read(self): return original.read()
            def initialize(self, digest): return original.initialize(digest)
            def advance(self, expected_generation, expected_sha256, new_sha256): return False
        self.store.anchor = RefusingAdvanceAnchor()
        result = self.persist_directly(first, "2026-01-05T12:00:00.000000Z")
        self.assertEqual(result.failure, FailureCode.RECOVERY_REQUIRED)
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM records").fetchone()[0], 1)

    def test_persistence_rejects_invalid_validation_timestamp(self):
        first = snapshot(1, "capture-1")
        result = self.persist_directly(first, "not-a-timestamp")
        self.assertEqual(result.failure, FailureCode.INVALID_TIMESTAMP)
        with sqlite3.connect(self.db) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM records").fetchone()[0], 0)

    def test_persistence_layer_rejects_duplicate_evidence_id(self):
        first = snapshot(1, "capture-1")
        accepted = self.persist_directly(first, "2026-01-05T12:00:00.000000Z")
        self.assertTrue(accepted.accepted, accepted.failure)
        duplicate = snapshot(2, "capture-2", "2026-01-05T12:00:02.000000Z",
                             evidence_id="snapshot-1")
        result = self.persist_directly(duplicate, "2026-01-05T12:00:02.000000Z")
        self.assertEqual(result.failure, FailureCode.DUPLICATE_EVIDENCE_ID,
                         f"Expected persistence-layer evidence-ID rejection; got {result.failure}")
        self.assertEqual(self.ledger_state(first), (1, 1))

    def test_persistence_layer_rejects_duplicate_capture_id(self):
        first = snapshot(1, "capture-1")
        accepted = self.persist_directly(first, "2026-01-05T12:00:00.000000Z")
        self.assertTrue(accepted.accepted, accepted.failure)
        duplicate = snapshot(2, "capture-1", "2026-01-05T12:00:02.000000Z",
                             evidence_id="snapshot-new")
        result = self.persist_directly(duplicate, "2026-01-05T12:00:02.000000Z")
        self.assertEqual(result.failure, FailureCode.DUPLICATE_CAPTURE_ID,
                         f"Expected persistence-layer capture-ID rejection; got {result.failure}")
        self.assertEqual(self.ledger_state(first), (1, 1))

    def test_persistence_layer_rejects_sequence_gap(self):
        first = snapshot(1, "capture-1")
        accepted = self.persist_directly(first, "2026-01-05T12:00:00.000000Z")
        self.assertTrue(accepted.accepted, accepted.failure)
        gap = snapshot(3, "capture-3", "2026-01-05T12:00:02.000000Z",
                       evidence_id="snapshot-gap")
        result = self.persist_directly(gap, "2026-01-05T12:00:02.000000Z")
        self.assertEqual(result.failure, FailureCode.SEQUENCE_GAP,
                         f"Expected persistence-layer sequence-gap rejection; got {result.failure}")
        self.assertEqual(self.ledger_state(first), (1, 1))

    def test_new_capture_with_identical_payload_and_valid_sequence_is_accepted(self):
        first=snapshot(1,"capture-1","2026-01-05T12:00:00.000000Z")
        r1=self.consume(first,"capture-1",NOW);self.assertTrue(r1.accepted,r1.failed_checks)
        self.store=ReplayStore(self.db,self.cp,anchor=self.anchor)
        second=snapshot(2,"capture-2","2026-01-05T12:00:01.000000Z")
        r2=self.consume(second,"capture-2",datetime(2026,1,5,12,0,1,tzinfo=timezone.utc))
        self.assertTrue(r2.accepted,r2.failed_checks)
        self.store=ReplayStore(self.db,self.cp,anchor=self.anchor)
        self.assertEqual(self.store.prior_state_for(parse_envelope(second, reference_policy())[0]).high_watermark,2)

    def test_exact_envelope_evidence_id_capture_id_and_old_restart_replay_are_rejected(self):
        raw=snapshot(1,"capture-1")
        self.assertTrue(self.consume(raw,"capture-1",NOW).accepted)
        self.store=ReplayStore(self.db,self.cp,anchor=self.anchor)
        result=self.consume(raw,"capture-1",datetime(2026,1,5,12,0,1,tzinfo=timezone.utc))
        self.assertIn(FailureCode.DUPLICATE_EVIDENCE_ID,result.failed_checks)
        changed_id=snapshot(2,"capture-1","2026-01-05T12:00:02.000000Z",evidence_id="snapshot-new")
        result=self.consume(changed_id,"capture-1",datetime(2026,1,5,12,0,2,tzinfo=timezone.utc))
        self.assertIn(FailureCode.DUPLICATE_CAPTURE_ID,result.failed_checks)
        changed_payload=snapshot(2,"capture-2","2026-01-05T12:00:02.000000Z",equity="1001.00",evidence_id="snapshot-1")
        result=self.consume(changed_payload,"capture-2",datetime(2026,1,5,12,0,2,tzinfo=timezone.utc))
        self.assertIn(FailureCode.DUPLICATE_EVIDENCE_ID,result.failed_checks)
        self.store=ReplayStore(self.db,self.cp,anchor=self.anchor)
        self.assertEqual(self.store.high_watermark(stream_identity(parse_envelope(raw, reference_policy())[0])),1)

    def test_same_payload_with_invalid_sequence_stale_time_or_identity_is_rejected(self):
        raw=snapshot(1,"capture-1")
        self.assertTrue(self.consume(raw,"capture-1",NOW).accepted)
        sequence=snapshot(1,"capture-2","2026-01-05T12:00:01.000000Z",evidence_id="snapshot-seq-reuse")
        result=self.consume(sequence,"capture-2",datetime(2026,1,5,12,0,1,tzinfo=timezone.utc))
        self.assertIn(FailureCode.SEQUENCE_ROLLBACK,result.failed_checks)
        stale=snapshot(2,"capture-2","2026-01-05T11:00:00.000000Z",evidence_id="snapshot-stale")
        result=self.consume(stale,"capture-2",datetime(2026,1,5,12,0,2,tzinfo=timezone.utc))
        self.assertIn(FailureCode.STALE_EVIDENCE,result.failed_checks)
        wrong=expected("account_snapshot",capture="capture-2",account="account-other")
        _,_,trust=create_test_keys()
        set_test_clock(datetime(2026,1,5,12,0,2,tzinfo=timezone.utc))
        result=validate_and_consume_evidence(snapshot(2,"capture-2","2026-01-05T12:00:02.000000Z",evidence_id="snapshot-wrong-account"),
            expected_identity=wrong,policy_registry=registry(),policy_version="offline-synthetic-v1",replay_store=self.store,trust_material=trust,
            )
        self.assertIn(FailureCode.ACCOUNT_MISMATCH,result.failed_checks)

    def test_sequence_gap_is_rejected_and_state_does_not_advance(self):
        raw=snapshot(1,"capture-1");self.assertTrue(self.consume(raw,"capture-1",NOW).accepted)
        gap=snapshot(3,"capture-3","2026-01-05T12:00:02.000000Z",evidence_id="snapshot-gap")
        result=self.consume(gap,"capture-3",datetime(2026,1,5,12,0,2,tzinfo=timezone.utc))
        self.assertIn(FailureCode.SEQUENCE_GAP,result.failed_checks)
        self.store=ReplayStore(self.db,self.cp,anchor=self.anchor)
        parsed=parse_envelope(raw, reference_policy())[0]
        self.assertEqual(self.store.high_watermark(stream_identity(parsed)),1)

    def test_same_payload_with_wrong_server_and_invalid_provenance_is_rejected(self):
        raw=snapshot(1,"capture-1");self.assertTrue(self.consume(raw,"capture-1",NOW).accepted)
        m=json.loads(snapshot(2,"capture-2","2026-01-05T12:00:01.000000Z",evidence_id="wrong-server"))
        m["server_id"]="server-2";m["content_hash"]="0"*64
        m["content_hash"]=content_digest(m)
        set_test_clock(datetime(2026,1,5,12,0,1,tzinfo=timezone.utc))
        result=validate_and_consume_evidence(canonical_json(m),expected_identity=expected("account_snapshot",capture="capture-2"),
            policy_registry=registry(),policy_version="offline-synthetic-v1",replay_store=self.store,trust_material=self.trust,
            )
        self.assertIn(FailureCode.SERVER_MISMATCH,result.failed_checks)
        m=json.loads(snapshot(2,"capture-2","2026-01-05T12:00:01.000000Z",evidence_id="class-d"))
        m["evidence_class"]="D_CALLER_SUPPLIED_UNTRUSTED";m["collector_id"]=None;m["collector_version"]=None;m["content_hash"]=content_digest(m)
        result=validate_and_consume_evidence(canonical_json(m),expected_identity=expected("account_snapshot",capture="capture-2"),
            policy_registry=registry(),policy_version="offline-synthetic-v1",replay_store=self.store,trust_material=self.trust,
            )
        self.assertIn(FailureCode.UNTRUSTED_EVIDENCE_CLASS,result.failed_checks)

    def test_concurrent_duplicate_capture_commits_at_most_once(self):
        from concurrent.futures import ThreadPoolExecutor
        raw=snapshot(1,"capture-race")
        def call(_): return self.consume(raw,"capture-race",NOW)
        with ThreadPoolExecutor(max_workers=8) as pool: results=list(pool.map(call,range(8)))
        self.assertEqual(sum(r.accepted for r in results),1)
        self.store=ReplayStore(self.db,self.cp,anchor=self.anchor)
        parsed=parse_envelope(raw, reference_policy())[0]
        self.assertEqual(self.store.high_watermark(stream_identity(parsed)),1)

    def test_new_id_old_capture_and_new_capture_reused_id_are_both_rejected(self):
        raw=snapshot(1,"capture-1");self.assertTrue(self.consume(raw,"capture-1",NOW).accepted)
        new_id_old_capture=snapshot(2,"capture-1","2026-01-05T12:00:01.000000Z",evidence_id="snapshot-new")
        self.assertIn(FailureCode.DUPLICATE_CAPTURE_ID,self.consume(new_id_old_capture,"capture-1",datetime(2026,1,5,12,0,1,tzinfo=timezone.utc)).failed_checks)
        old_id_new_capture=snapshot(2,"capture-2","2026-01-05T12:00:01.000000Z",evidence_id="snapshot-1")
        self.assertIn(FailureCode.DUPLICATE_EVIDENCE_ID,self.consume(old_id_new_capture,"capture-2",datetime(2026,1,5,12,0,1,tzinfo=timezone.utc)).failed_checks)


    def test_public_api_rejects_caller_supplied_future_clock_without_state_mutation(self):
        """F-7 mitigation: no public API accepts a caller-controlled validation time."""
        future = datetime(2099, 6, 1, 0, 0, 0, tzinfo=timezone.utc)
        future_record = snapshot(
            1, "capture-future", "2099-06-01T00:00:00.000000Z",
            evidence_id="snapshot-future-clock")
        with self.assertRaises(TypeError):
            validate_and_consume_evidence(
                future_record, expected_identity=expected("account_snapshot", capture="capture-future"),
                policy_registry=registry(), policy_version="offline-synthetic-v1",
                replay_store=self.store, trust_material=self.trust, now=future,
            )
        self.assertEqual(self.ledger_state(future_record), (0, 0))

        legitimate_record = snapshot(
            1, "capture-legitimate", "2026-01-05T12:00:00.000000Z",
            evidence_id="snapshot-legitimate-after-clock-attack")
        accepted = self.consume(legitimate_record, "capture-legitimate", NOW)
        self.assertTrue(accepted.accepted, accepted.failed_checks)
        self.assertEqual(self.ledger_state(legitimate_record), (1, 1))


if __name__=="__main__": unittest.main()
