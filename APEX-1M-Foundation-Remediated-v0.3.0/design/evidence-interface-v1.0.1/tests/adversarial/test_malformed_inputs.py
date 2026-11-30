import copy
import json
import unittest
from unittest.mock import patch
from evidence_interface.canonicalization import canonical_json, parse_json
from evidence_interface.enums import FailureCode, Outcome
from evidence_interface.validation import validate_evidence
from tests.support import NOW, create_test_keys, expected, initial_prior, make_mapping, registry, seal


class MalformedInputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, _, cls.trust = create_test_keys()
        cls.policy = registry()

    def validate(self, data):
        return validate_evidence(data, expected_identity=expected(), policy_registry=self.policy,
            policy_version="offline-synthetic-v1", prior_state=initial_prior(), trust_material=self.trust)

    def test_none_strings_numbers_lists_and_nested_objects_never_crash(self):
        for value in (None, "not-json", 17, ["x"], {"unexpected": {"x": 1}}, b"[]"):
            result = self.validate(value)
            with self.subTest(type=type(value).__name__): self.assertFalse(result.accepted)

    def test_duplicate_keys_and_invalid_utf8_fail_closed(self):
        duplicate = self.validate(b'{"schema_version":"1.0","schema_version":"1.0"}')
        self.assertTrue(duplicate.failed_checks)
        bad_utf = self.validate(b'\xff')
        self.assertTrue(bad_utf.failed_checks)

    def test_oversized_and_deep_payloads_rejected(self):
        policy = self.policy.get("offline-synthetic-v1")
        with self.assertRaises(Exception):
            parse_json(b'"' + b'a' * (policy.max_envelope_bytes + 1) + b'"', max_bytes=policy.max_envelope_bytes, max_depth=policy.max_nesting_depth, max_string_length=policy.max_string_length)
        nested = b'0'
        for _ in range(policy.max_nesting_depth + 2): nested = b'[' + nested + b']'
        self.assertFalse(self.validate(nested).accepted)

    def test_malformed_schema_fields_do_not_coerce(self):
        for field, value in (("sequence_number", "1"), ("record_count", True), ("account_id", None), ("capture_timestamp", "2026-01-05T12:00:00Z")):
            m = make_mapping(); m[field] = value
            result = self.validate(seal(m))
            with self.subTest(field=field): self.assertFalse(result.accepted)

    def test_invalid_unicode_surrogate_is_rejected(self):
        with self.assertRaises(Exception): canonical_json({"x": "\ud800"})

    def test_unexpected_internal_exception_is_stable_error_not_pass(self):
        raw = seal(make_mapping())
        with patch("evidence_interface.validation.identity_failures", side_effect=RuntimeError("private diagnostic")):
            result = self.validate(raw)
        self.assertEqual(result.outcome, Outcome.REJECTED)
        self.assertIn(FailureCode.INTERNAL_VALIDATION_ERROR, result.failed_checks)
        self.assertEqual(result.safe_diagnostic, "RuntimeError")
        self.assertNotIn("private diagnostic", result.safe_diagnostic)

    def test_same_bytes_and_context_keep_decision_stable_but_sample_ids_are_unique(self):
        raw = seal(make_mapping())
        first = self.validate(raw)
        second = self.validate(raw)
        self.assertEqual(first.outcome, second.outcome)
        self.assertEqual(first.accepted, second.accepted)
        self.assertEqual(first.failed_checks, second.failed_checks)
        self.assertEqual(first.validation_timestamp, second.validation_timestamp)
        self.assertEqual(first.clock_source_id, second.clock_source_id)
        self.assertNotEqual(first.clock_sample_id, second.clock_sample_id)

    def test_crypto_metadata_is_excluded_only_to_avoid_circular_hashing(self):
        m = make_mapping(); original = __import__("evidence_interface.hashing", fromlist=["content_digest"]).content_digest(m)
        m["signature_metadata"] = {"algorithm": "test", "signature_b64": "synthetic"}
        self.assertEqual(original, __import__("evidence_interface.hashing", fromlist=["content_digest"]).content_digest(m))
        m["account_id"] = "account-2"
        self.assertNotEqual(original, __import__("evidence_interface.hashing", fromlist=["content_digest"]).content_digest(m))


if __name__ == "__main__": unittest.main()
