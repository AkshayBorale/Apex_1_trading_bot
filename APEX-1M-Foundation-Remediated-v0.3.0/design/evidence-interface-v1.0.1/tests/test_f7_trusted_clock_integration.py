"""F-7: public validation and persistence are bound to the installed clock authority."""
import sqlite3
from pathlib import Path

import pytest

from evidence_interface import clock as clock_module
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


def test_public_validation_api_does_not_accept_a_caller_supplied_clock():
    _, _, trust = create_test_keys()
    with pytest.raises(TypeError):
        validate_evidence(
            seal(make_mapping()), expected_identity=expected(), policy_registry=registry(),
            policy_version="offline-synthetic-v1", prior_state=None, trust_material=trust,
            now=NOW.replace(year=2099),
        )
