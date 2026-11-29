"""Adversarial tests for durable clock provenance (F-7 Phase 3).

These tests prove that which trusted clock source and which clock sample
authorized a replay event is durably stored with the event, survives a store
restart, is persisted atomically with the event, and that legacy stores
without provenance columns migrate cleanly with NULL (honest, never
fabricated) provenance for historical rows.
"""
import hashlib
import json
import sqlite3

import pytest

from evidence_interface.replay import ReplayStore
from evidence_interface.validation import validate_and_consume_evidence
from tests.support import (
    MemoryAnchor, create_test_keys, expected, make_mapping, registry,
    seal, synthetic_ready,
)


def _legacy_store(tmp_path):
    """Build a pre-provenance store (9-column records table) and return paths.

    The digest/checkpoint/anchor use the legacy 9-column digest so the store
    looks exactly as v1.0.0 left it before the provenance migration.
    """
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


def test_legacy_store_without_provenance_columns_migrates_and_remains_readable(tmp_path):
    db, cp, anchor = _legacy_store(tmp_path)

    # Opening with current code migrates (adds NULL provenance columns) and the
    # store stays internally consistent (digest == checkpoint == anchor).
    store = ReplayStore(db, cp, anchor=anchor)

    # Historical row keeps NULL provenance: represented honestly, never fabricated.
    with sqlite3.connect(str(db)) as c:
        row = c.execute(
            "SELECT clock_source_id, clock_sample_id, clock_uncertainty_ms "
            "FROM records WHERE evidence_id='ev-legacy'"
        ).fetchone()
    assert row == (None, None, None)

    # The migrated store remains usable.
    assert store.high_watermark("broker|server|account|-|-|account_snapshot") == 1
    assert store.recovery_state().value == "READY"


def test_event_persisted_through_validation_carries_clock_provenance(tmp_path):
    anchor = MemoryAnchor()
    store = synthetic_ready(ReplayStore.initialize_synthetic_test_store(
        tmp_path / "ledger.sqlite", tmp_path / "ledger.checkpoint.json", anchor=anchor))
    _, _, trust = create_test_keys()
    wire = seal(make_mapping())
    result = validate_and_consume_evidence(
        wire, expected_identity=expected(), policy_registry=registry(),
        policy_version="offline-synthetic-v1", replay_store=store, trust_material=trust,
    )
    assert result.accepted, result.failed_checks

    # The replay event and its provenance are durable columns of the same row.
    sid = "BrokerSynthetic|server-1|account-1|collector-synthetic|-|account_snapshot"
    with sqlite3.connect(str(store.db_path)) as c:
        row = c.execute(
            "SELECT clock_source_id, clock_sample_id, clock_uncertainty_ms "
            "FROM records WHERE evidence_id=?", (result.evidence_id,)
        ).fetchone()
    assert row == (result.clock_source_id, result.clock_sample_id, result.clock_uncertainty_ms)
    assert row[0] is not None and row[1] is not None


def test_provenance_survives_store_restart(tmp_path):
    anchor = MemoryAnchor()
    store = synthetic_ready(ReplayStore.initialize_synthetic_test_store(
        tmp_path / "ledger.sqlite", tmp_path / "ledger.checkpoint.json", anchor=anchor))
    _, _, trust = create_test_keys()
    wire = seal(make_mapping())
    result = validate_and_consume_evidence(
        wire, expected_identity=expected(), policy_registry=registry(),
        policy_version="offline-synthetic-v1", replay_store=store, trust_material=trust,
    )
    assert result.accepted

    # Reopen the store (simulating a process restart) and re-read provenance.
    reopened = ReplayStore(tmp_path / "ledger.sqlite", tmp_path / "ledger.checkpoint.json", anchor=anchor)
    with sqlite3.connect(str(reopened.db_path)) as c:
        row = c.execute(
            "SELECT clock_source_id, clock_sample_id, clock_uncertainty_ms "
            "FROM records WHERE evidence_id=?", (result.evidence_id,)
        ).fetchone()
    assert row == (result.clock_source_id, result.clock_sample_id, result.clock_uncertainty_ms)
    assert reopened.high_watermark(
        "BrokerSynthetic|server-1|account-1|collector-synthetic|-|account_snapshot") == 1


@pytest.mark.parametrize("bad_value", ["not-a-number", "", "  ", "nan", "inf"])
def test_malformed_chrony_numbers_fail_closed(monkeypatch, bad_value):
    from evidence_interface import clock as clock_module
    from evidence_interface.clock import ChronyNTSClock, ClockFault

    tracking = ("Reference ID    : CB00710F (1.ntp.ubuntu.com)\n"
                "Stratum         : 3\n"
                "System time     : %s seconds slow of NTP time\n"
                "Root delay      : 0.013639022 seconds\n"
                "Root dispersion : 0.001100737 seconds\n"
                "Leap status     : Normal\n" % bad_value)
    sources = ("^* 1.ntp.ubuntu.com               2   6   377    15   -10us[ -12us] +/-  2ms\n")
    authdata = ("1.ntp.ubuntu.com              NTS     6   30  128  14d    0   0    8   64\n")

    class FakeChrony:
        def __call__(self, args, **kwargs):
            from types import SimpleNamespace
            command = args[-1]
            return SimpleNamespace(returncode=0, stdout={"tracking": tracking,
                                                         "sources": sources,
                                                         "authdata": authdata}[command], stderr="")

    monkeypatch.setattr(clock_module.subprocess, "run", FakeChrony())
    wall_values = iter([1_767_600_000_000_000_000 + 1_000_000_000 * i for i in range(10)])
    mono_values = iter([1_000_000_000 + 1_000_000_000 * i for i in range(10)])
    monkeypatch.setattr(clock_module.time, "time_ns", lambda: next(wall_values))
    monkeypatch.setattr(clock_module.time, "monotonic_ns", lambda: next(mono_values))
    clock = ChronyNTSClock(approved_sources={"1.ntp.ubuntu.com"})
    with pytest.raises(ClockFault, match="CHRONY_INVALID_SYSTEM_TIME"):
        clock.sample()
