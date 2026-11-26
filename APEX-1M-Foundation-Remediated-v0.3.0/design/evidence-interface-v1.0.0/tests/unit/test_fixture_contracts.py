import unittest
from pathlib import Path
from evidence_interface.enums import FailureCode
from evidence_interface.schema import parse_envelope
from evidence_interface.validation import validate_evidence
from tests.support import NOW, create_test_keys, expected, initial_prior, registry

HERE = Path(__file__).resolve().parents[2]


class FixtureContractTests(unittest.TestCase):
    def test_valid_fixture_is_canonical_and_parseable(self):
        raw=(HERE/"fixtures/valid/account_snapshot.json").read_bytes()
        env, failures=parse_envelope(raw,registry().get("offline-synthetic-v1"))
        self.assertIsNotNone(env,failures)

    def test_duplicate_key_fixture_is_rejected(self):
        raw=(HERE/"fixtures/invalid/duplicate_json_key.json").read_bytes()
        env, failures=parse_envelope(raw,registry().get("offline-synthetic-v1"))
        self.assertIsNone(env); self.assertIn("DUPLICATE_JSON_KEY",failures)

    def test_tampered_fixture_fails_content_hash(self):
        raw=(HERE/"fixtures/adversarial/tampered_content.json").read_bytes()
        env, failures=parse_envelope(raw,registry().get("offline-synthetic-v1"))
        self.assertIsNone(env); self.assertIn("CONTENT_HASH_MISMATCH",failures)

    def test_class_d_fixture_is_never_accepted(self):
        raw=(HERE/"fixtures/adversarial/class_d_caller.json").read_bytes()
        _,_,trust=create_test_keys()
        result=validate_evidence(raw,expected_identity=expected(),policy_registry=registry(),
            policy_version="offline-synthetic-v1",prior_state=initial_prior(),trust_material=trust,now=NOW)
        self.assertIn(FailureCode.UNTRUSTED_EVIDENCE_CLASS,result.failed_checks)


if __name__ == "__main__": unittest.main()
