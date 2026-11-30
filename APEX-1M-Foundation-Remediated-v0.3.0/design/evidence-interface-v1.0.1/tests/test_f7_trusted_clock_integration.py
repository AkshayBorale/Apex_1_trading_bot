"""F-7: public validation and persistence are bound to the installed clock authority."""
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from evidence_interface import clock as clock_module
from evidence_interface.clock import ChronyNTSClock, ClockSample
from evidence_interface.enums import FailureCode
from evidence_interface.replay import ReplayStore
from evidence_interface.schema import parse_envelope
from evidence_interface.policy import reference_policy
from evidence_interface.sequence import stream_identity
from evidence_interface.validation import validate_evidence, validate_and_consume_evidence
from tests.support import (
    NOW, MemoryAnchor, create_test_keys, expected, make_mapping, registry,
    seal, synthetic_ready,
)


def test_validation_fails_closed_when_no_trusted_clock_is_installed(monkeypatch):
    _, _, trust = create_test_keys()
    monkeypatch.setattr(clock_module, "_CLOCK_AUTHORITY", None)
    result = validate_evidence(
        seal(make_mapping()), expected_identity=expected(), policy_registry=registry(),
        policy_version="offline-synthetic-v1", prior_state=None, trust_material=trust,
    )
    assert result.accepted is False
    assert result.failed_checks == (FailureCode.CLOCK_UNTRUSTED,)
    assert result.recovery_required is True
    assert result.clock_source_id is None


def test_clock_failure_precedes_any_replay_state_read_or_mutation(monkeypatch, tmp_path):
    anchor = MemoryAnchor()
    db = tmp_path / "ledger.sqlite"
    checkpoint = tmp_path / "ledger.checkpoint.json"
    store = synthetic_ready(ReplayStore.initialize_synthetic_test_store(db, checkpoint, anchor=anchor))
    _, _, trust = create_test_keys()
    wire = seal(make_mapping())
    before_digest = store._database_digest()
    before_checkpoint = checkpoint.read_bytes()
    before_anchor = anchor.read()

    def forbidden_state_read():
        raise AssertionError("replay state must not be read when trusted clock is unavailable")

    monkeypatch.setattr(store, "recovery_state", forbidden_state_read)
    monkeypatch.setattr(clock_module, "_CLOCK_AUTHORITY", None)
    result = validate_and_consume_evidence(
        wire, expected_identity=expected(), policy_registry=registry(),
        policy_version="offline-synthetic-v1", replay_store=store, trust_material=trust,
    )
    assert result.failed_checks == (FailureCode.CLOCK_UNTRUSTED,)
    assert store._database_digest() == before_digest
    assert checkpoint.read_bytes() == before_checkpoint
    assert anchor.read() == before_anchor
    parsed, failures = parse_envelope(wire, reference_policy())
    assert parsed is not None, failures
    assert store.high_watermark(stream_identity(parsed)) == 0


def test_one_immutable_clock_sample_flows_through_validation_and_replay_persistence(tmp_path):
    authority = clock_module._CLOCK_AUTHORITY
    assert authority is not None
    anchor = MemoryAnchor()
    store = synthetic_ready(ReplayStore.initialize_synthetic_test_store(
        tmp_path / "ledger.sqlite", tmp_path / "ledger.checkpoint.json", anchor=anchor
    ))
    authority.sample_calls = 0
    _, _, trust = create_test_keys()
    wire = seal(make_mapping())
    result = validate_and_consume_evidence(
        wire, expected_identity=expected(), policy_registry=registry(),
        policy_version="offline-synthetic-v1", replay_store=store, trust_material=trust,
    )
    assert result.accepted, result.failed_checks
    assert authority.sample_calls == 1
    assert result.clock_source_id == "SYNTHETIC_TEST_CLOCK"
    assert result.clock_sample_id and len(result.clock_sample_id) == 64
    assert result.clock_uncertainty_ms == 0.0
    with sqlite3.connect(store.db_path) as conn:
        row = conn.execute(
            "SELECT validation_timestamp, clock_source_id, clock_sample_id, clock_uncertainty_ms "
            "FROM records"
        ).fetchone()
    assert row[0] == result.validation_timestamp
    assert row[1] == result.clock_source_id
    assert row[2] == result.clock_sample_id
    assert row[3] == result.clock_uncertainty_ms


def test_same_process_module_authority_replacement_is_documented_trust_boundary(monkeypatch):
    class SameProcessReplacement:
        def sample(self):
            return ClockSample(
                wall_utc=datetime(2026, 11, 30, tzinfo=timezone.utc),
                monotonic_ns=1,
                source_id="REPLACED_IN_PROCESS",
                uncertainty_ms=0.0,
                sample_id="a" * 64,
                synchronized=True,
            )

    # This is an intentional limitation test, not an approved installation
    # path: hostile code already executing in-process can replace private
    # module state. Isolation requires a separate OS process and authenticated IPC.
    monkeypatch.setattr(clock_module, "_CLOCK_AUTHORITY", SameProcessReplacement())
    sample = clock_module.trusted_clock_sample()
    assert sample.source_id == "REPLACED_IN_PROCESS"


def test_concurrent_clock_sampling_and_recovery_are_serialized(monkeypatch):
    clock = ChronyNTSClock(approved_sources={"ntp.example.test"})
    samples = [
        ClockSample(datetime(2026, 11, 30, tzinfo=timezone.utc), 1_000_000_000,
                    "ntp.example.test", 1.0, "1" * 64),
        ClockSample(datetime(2026, 11, 30, tzinfo=timezone.utc) + timedelta(seconds=1),
                    2_000_000_000, "ntp.example.test", 1.0, "2" * 64),
    ]
    first_read_entered = threading.Event()
    release_first_read = threading.Event()
    recovery_started = threading.Event()
    counter_lock = threading.Lock()
    calls = {"count": 0}

    def read_sample():
        with counter_lock:
            index = calls["count"]
            calls["count"] += 1
        if index == 0:
            first_read_entered.set()
            assert release_first_read.wait(timeout=3)
        return samples[index]

    monkeypatch.setattr(clock, "_read_healthy_sample", read_sample)

    with ThreadPoolExecutor(max_workers=2) as executor:
        sample_future = executor.submit(clock.sample)
        assert first_read_entered.wait(timeout=3)

        def recover():
            recovery_started.set()
            return clock.recover_after_verified_clock_health()

        recovery_future = executor.submit(recover)
        assert recovery_started.wait(timeout=3)
        # Recovery has started but cannot enter the provider while sample()
        # holds the same adapter lock.
        assert calls["count"] == 1
        release_first_read.set()
        first = sample_future.result(timeout=3)
        recovered = recovery_future.result(timeout=3)

    assert calls["count"] == 2
    assert recovered.wall_utc > first.wall_utc
    assert recovered.monotonic_ns > first.monotonic_ns
    assert clock._last_sample == recovered


def test_public_validation_api_does_not_accept_a_caller_supplied_clock():
    _, _, trust = create_test_keys()
    with pytest.raises(TypeError):
        validate_evidence(
            seal(make_mapping()), expected_identity=expected(), policy_registry=registry(),
            policy_version="offline-synthetic-v1", prior_state=None, trust_material=trust,
            now=NOW.replace(year=2099),
        )
