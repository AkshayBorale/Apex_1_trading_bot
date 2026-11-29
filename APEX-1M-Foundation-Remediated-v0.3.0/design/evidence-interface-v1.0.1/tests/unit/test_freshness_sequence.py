import copy
import unittest
from datetime import datetime, timezone
from dataclasses import replace
from evidence_interface.enums import FailureCode, Outcome
from evidence_interface.models import PriorStreamState
from evidence_interface.policy import InvalidConfiguration, PolicyRegistry, make_policy, reference_policy
from evidence_interface.validation import validate_bundle, validate_evidence
from tests.support import NOW, create_test_keys, expected, initial_prior, make_mapping, registry, seal, set_test_clock


def validate(mapping, *, now=NOW, prior=None, policy=None, kind="account_snapshot"):
    set_test_clock(now)
    _, _, trust = create_test_keys()
    return validate_evidence(seal(mapping), expected_identity=expected(kind), policy_registry=policy or registry(), policy_version="offline-synthetic-v1", prior_state=prior if prior is not None else initial_prior(kind), trust_material=trust)


class FreshnessSequenceTests(unittest.TestCase):
    def test_age_exact_boundary_accepted_and_one_microsecond_over_rejected(self):
        m = make_mapping(); m["source_timestamp"] = "2026-01-05T11:59:00.000000Z"
        m["completion_metadata"]["query_window_start"] = "2026-01-05T11:58:00.000000Z"
        m["query_window_start"] = "2026-01-05T11:58:00.000000Z"
        page = m["completion_metadata"]["pages"][0]; page["covered_start"] = m["query_window_start"]
        from tests.unit.test_completeness import finish
        exact = finish(m)
        _, _, trust = create_test_keys()
        self.assertEqual(validate_evidence(exact, expected_identity=expected(), policy_registry=registry(), policy_version="offline-synthetic-v1", prior_state=initial_prior(), trust_material=trust).outcome, Outcome.ACCEPT_FOR_SYNTHETIC_TEST)
        now_over = datetime(2026, 1, 5, 12, 0, 0, 1, tzinfo=timezone.utc)
        set_test_clock(now_over)
        result = validate_evidence(exact, expected_identity=expected(), policy_registry=registry(), policy_version="offline-synthetic-v1", prior_state=initial_prior(), trust_material=trust)
        self.assertIn(FailureCode.STALE_EVIDENCE, result.failed_checks)

    def test_future_skew_exact_boundary_and_one_microsecond_over(self):
        m = make_mapping(); m["capture_timestamp"] = m["source_timestamp"] = "2026-01-05T12:00:02.000000Z"
        m["capture_timestamp"] = m["source_timestamp"] = "2026-01-05T12:00:02.000000Z"
        m["query_window_end"] = m["completion_metadata"]["query_window_end"] = "2026-01-05T12:00:02.000000Z"
        m["query_window_start"] = "2026-01-05T12:00:01.000000Z"; m["completion_metadata"]["query_window_start"] = m["query_window_start"]
        m["completion_metadata"]["pages"][0]["covered_start"] = m["query_window_start"]
        m["completion_metadata"]["pages"][0]["covered_end"] = m["query_window_end"]
        from tests.unit.test_completeness import finish
        raw = finish(m)
        now = datetime(2026, 1, 5, 12, 0, 0, tzinfo=timezone.utc)
        _, _, trust = create_test_keys()
        set_test_clock(now)
        self.assertEqual(validate_evidence(raw, expected_identity=expected(), policy_registry=registry(), policy_version="offline-synthetic-v1", prior_state=initial_prior(), trust_material=trust).outcome, Outcome.ACCEPT_FOR_SYNTHETIC_TEST)
        now_minus_micro = datetime(2026, 1, 5, 11, 59, 59, 999999, tzinfo=timezone.utc)
        set_test_clock(now_minus_micro)
        self.assertIn(FailureCode.FUTURE_TIMESTAMP, validate_evidence(raw, expected_identity=expected(), policy_registry=registry(), policy_version="offline-synthetic-v1", prior_state=initial_prior(), trust_material=trust).failed_checks)

    def test_stale_position_surface_uses_its_own_threshold(self):
        ages = dict(reference_policy().max_age_seconds_by_surface); ages["position_snapshot"] = 5
        pol = registry(ages=ages)
        m = make_mapping("position_snapshot"); m["capture_timestamp"] = m["source_timestamp"] = "2026-01-05T11:59:54.999999Z"
        m["query_window_start"] = m["completion_metadata"]["query_window_start"] = "2026-01-05T11:58:54.999999Z"
        m["completion_metadata"]["pages"][0]["covered_start"] = m["query_window_start"]
        from tests.unit.test_completeness import finish
        _, _, trust = create_test_keys()
        result = validate_evidence(finish(m), expected_identity=expected("position_snapshot"), policy_registry=pol, policy_version="offline-synthetic-v1", prior_state=initial_prior("position_snapshot"), trust_material=trust)
        self.assertIn(FailureCode.STALE_EVIDENCE, result.failed_checks)

    def test_source_capture_timestamp_inconsistency_rejected(self):
        m = make_mapping(); m["source_timestamp"] = "2026-01-05T12:00:01.000000Z"
        result = validate(m)
        self.assertIn(FailureCode.FUTURE_TIMESTAMP, result.failed_checks)

    def test_missing_naive_invalid_and_future_broker_dates_rejected(self):
        for value in (None, "bad-date", "2026-01-06"):
            m = make_mapping(); m["broker_trade_date"] = value
            result = validate(m)
            self.assertTrue(result.failed_checks)
        m = make_mapping(); m["capture_timestamp"] = "2026-01-05T12:00:00Z"
        self.assertTrue(validate(m).failed_checks)

    def test_prior_equal_timestamp_and_date_rollback_fail(self):
        m = make_mapping(sequence=2, capture_id="capture-2")
        prior = PriorStreamState("BrokerSynthetic|server-1|account-1|collector-synthetic|-|account_snapshot", 1, "2026-01-05T12:00:00.000000Z", "2026-01-05")
        self.assertIn(FailureCode.SEQUENCE_ROLLBACK, validate(m, prior=prior).failed_checks)
        m["capture_timestamp"] = m["source_timestamp"] = "2026-01-05T12:00:01.000000Z"
        m["broker_trade_date"] = "2026-01-04"
        result = validate(m, prior=prior)
        self.assertIn(FailureCode.SEQUENCE_ROLLBACK, result.failed_checks)

    def test_sequence_number_rollback_independent_of_timestamp_is_rejected(self):
        m = make_mapping(sequence=1, capture_id="capture-new")
        m["evidence_id"] = "new-id"; m["capture_timestamp"] = m["source_timestamp"] = "2026-01-05T12:00:01.000000Z"
        m["payload"]["equity"] = "1002.00"
        prior = PriorStreamState("BrokerSynthetic|server-1|account-1|collector-synthetic|-|account_snapshot", 1, "2026-01-05T11:59:00.000000Z", "2026-01-05")
        result = validate(m, prior=prior)
        self.assertIn(FailureCode.SEQUENCE_ROLLBACK, result.failed_checks)

    def test_trusted_clock_rollback_is_rejected_against_prior_validation_clock(self):
        m = make_mapping(sequence=2, capture_id="capture-2")
        m["capture_timestamp"] = m["source_timestamp"] = "2026-01-05T12:00:01.000000Z"
        prior = PriorStreamState("BrokerSynthetic|server-1|account-1|collector-synthetic|-|account_snapshot", 1,
            "2026-01-05T11:59:00.000000Z", "2026-01-05", last_validation_timestamp="2026-01-05T12:00:00.000000Z")
        now = datetime(2026, 1, 5, 12, 0, 0, tzinfo=timezone.utc)
        result = validate(m, prior=prior, now=now)
        self.assertIn(FailureCode.SEQUENCE_ROLLBACK, result.failed_checks)

    def test_first_sequence_must_be_one_and_gap_rejected(self):
        m = make_mapping(sequence=2, capture_id="capture-2")
        self.assertIn(FailureCode.SEQUENCE_GAP, validate(m).failed_checks)

    def test_prior_replay_ids_and_digest_rejected(self):
        m = make_mapping(sequence=2, capture_id="capture-2")
        from tests.support import seal as reseal
        prior = PriorStreamState("BrokerSynthetic|server-1|account-1|collector-synthetic|-|account_snapshot", 1, "2026-01-05T11:59:00.000000Z", "2026-01-05", ("evidence-account_snapshot-2",), (), ())
        self.assertIn(FailureCode.DUPLICATE_EVIDENCE_ID, validate(m, prior=prior).failed_checks)
        prior = replace(prior, evidence_ids=(), capture_ids=("capture-2",))
        self.assertIn(FailureCode.DUPLICATE_CAPTURE_ID, validate(m, prior=prior).failed_checks)

    def test_streams_have_independent_sequences_and_cross_stream_state_is_rejected(self):
        m = make_mapping("market_tick")
        prior = PriorStreamState("BrokerSynthetic|server-1|account-1|collector-synthetic|-|account_snapshot", 1, "2026-01-05T11:59:00.000000Z", "2026-01-05")
        _, _, trust = create_test_keys()
        result = validate_evidence(seal(m), expected_identity=expected("market_tick"), policy_registry=registry(), policy_version="offline-synthetic-v1", prior_state=prior, trust_material=trust, now=NOW)
        self.assertIn(FailureCode.CROSS_SURFACE_INCONSISTENCY, result.failed_checks)

    def test_policy_cannot_accept_gaps_or_omitted_surface_freshness(self):
        p = reference_policy()
        with self.assertRaises(InvalidConfiguration):
            make_policy(version="bad", max_envelope_bytes=100, max_record_count=10, max_page_count=10,
                max_string_length=20, max_nesting_depth=2, max_age_seconds_by_surface={"account_snapshot": 10},
                future_skew_seconds=1, max_cross_surface_skew_seconds=1, allow_sequence_gaps=True,
                accepted_schema_versions=("1.0",), broker_origin_required=False)
        with self.assertRaises(InvalidConfiguration): PolicyRegistry((p, p))

    def test_bundle_capture_coherence_rejects_mixed_capture(self):
        from evidence_interface.schema import parse_envelope
        p = registry().get("offline-synthetic-v1")
        a, _ = parse_envelope(seal(make_mapping()), p)
        m = make_mapping("market_tick", capture_id="different")
        b, _ = parse_envelope(seal(m), p)
        self.assertIn(FailureCode.CAPTURE_MISMATCH, validate_bundle((a, b), policy_registry=registry(), policy_version="offline-synthetic-v1"))


if __name__ == "__main__": unittest.main()
