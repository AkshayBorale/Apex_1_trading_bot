import base64
import copy
import hashlib
import hmac
import json
import unittest
from dataclasses import replace
from evidence_interface.enums import EvidenceClass, FailureCode, Outcome
from evidence_interface.hashing import content_digest
from evidence_interface.canonicalization import canonical_json
from evidence_interface.models import ExpectedIdentity, TrustedKey, TrustMaterial
from evidence_interface.validation import validate_evidence
from tests.support import NOW, create_test_keys, expected, initial_prior, make_mapping, registry, seal, set_test_clock


def run(raw, ident=None, cls="account_snapshot", reg=None, trust=None, now=NOW):
    set_test_clock(now)
    obj = json.loads(raw)
    kind = obj["evidence_type"]
    prior = initial_prior(kind, broker=obj["broker_id"], server=obj["server_id"], account=obj["account_id"], collector=obj["collector_id"], symbol=obj["symbol_id"])
    return validate_evidence(raw, expected_identity=ident or expected(cls), policy_registry=reg or registry(allow_synthetic_a=True), policy_version="offline-synthetic-v1", prior_state=prior, trust_material=trust)


class IdentityProvenanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.private, cls.local_key, cls.trust = create_test_keys()

    def test_correct_expected_identity_and_collector(self):
        raw = seal(make_mapping())
        result = run(raw, trust=self.trust)
        self.assertEqual(result.outcome, Outcome.ACCEPT_FOR_SYNTHETIC_TEST)

    def test_account_broker_server_and_capture_mismatch(self):
        raw = seal(make_mapping())
        cases = [("account", "wrong", "ACCOUNT_MISMATCH"), ("broker", "Other", "BROKER_MISMATCH"),
                 ("server", "other-server", "SERVER_MISMATCH"), ("capture", "other-capture", "CAPTURE_MISMATCH")]
        for attr, value, code in cases:
            ident = expected()
            result = run(raw, ident=replace(ident, **{attr + "_id": value}) if attr in ("account", "broker", "server") else replace(ident, capture_id=value), trust=self.trust)
            with self.subTest(code=code): self.assertIn(FailureCode[code], result.failed_checks)

    def test_symbol_and_surface_mismatch(self):
        mapping = make_mapping("market_tick")
        raw = seal(mapping)
        bad_symbol = replace(expected("market_tick"), symbol_id="XAUUSD")
        self.assertIn(FailureCode.SYMBOL_MISMATCH, run(raw, ident=bad_symbol, cls="market_tick", trust=self.trust).failed_checks)
        bad_surface = replace(expected(), surface_id="position_snapshot")
        self.assertIn(FailureCode.SURFACE_MISMATCH, run(raw, ident=bad_surface, trust=self.trust).failed_checks)

    def test_missing_expected_identity_fails_closed(self):
        raw = seal(make_mapping())
        ident = replace(expected(), account_id="")
        self.assertIn(FailureCode.SOURCE_IDENTITY_MISSING, run(raw, ident=ident, trust=self.trust).failed_checks)

    def test_collector_identity_mismatch(self):
        raw = seal(make_mapping())
        ident = replace(expected(), collector_id="collector-other")
        self.assertIn(FailureCode.COLLECTOR_MISMATCH, run(raw, ident=ident, trust=self.trust).failed_checks)

    def test_class_a_ephemeral_ed25519_interface_is_explicitly_synthetic(self):
        mapping = make_mapping(evidence_class=EvidenceClass.A_BROKER_CRYPTOGRAPHIC)
        raw = seal(mapping, signing_private=self.private)
        result = run(raw, trust=self.trust, reg=registry(allow_synthetic_a=True))
        self.assertEqual(result.outcome, Outcome.ACCEPT_FOR_SYNTHETIC_TEST)
        self.assertNotEqual(result.outcome.value, "AUTHENTICATED_BROKER_DATA")
        self.assertEqual(self.trust.signature_keys[0].trust_origin, "SYNTHETIC_TEST_ONLY")

    def test_class_a_missing_unknown_revoked_and_invalid_signature_rejected(self):
        mapping = make_mapping(evidence_class=EvidenceClass.A_BROKER_CRYPTOGRAPHIC)
        raw = seal(mapping, signing_private=self.private)
        self.assertIn(FailureCode.TRUSTED_KEY_MISSING, run(raw, trust=None, reg=registry(allow_synthetic_a=True)).failed_checks)
        revoked_key = replace(self.trust.signature_keys[0], status="REVOKED")
        revoked = replace(self.trust, signature_keys=(revoked_key,))
        self.assertIn(FailureCode.TRUSTED_KEY_REVOKED, run(raw, trust=revoked, reg=registry(allow_synthetic_a=True)).failed_checks)
        obj = json.loads(raw); obj["signature_metadata"]["signature_b64"] = base64.b64encode(b"x" * 64).decode("ascii")
        invalid = run(canonical_json(obj), trust=self.trust, reg=registry(allow_synthetic_a=True))
        self.assertIn(FailureCode.SIGNATURE_INVALID, invalid.failed_checks)
        unsupported_policy = registry(allow_synthetic_a=False)
        self.assertIn(FailureCode.UNSUPPORTED_EVIDENCE_CLASS, run(raw, trust=self.trust, reg=unsupported_policy).failed_checks)

    def test_class_b_requires_registered_collector_metadata(self):
        raw = seal(make_mapping(evidence_class=EvidenceClass.B_TRUSTED_LOCAL))
        no_collector = replace(self.trust, collectors=())
        self.assertIn(FailureCode.UNSUPPORTED_EVIDENCE_CLASS, run(raw, trust=no_collector).failed_checks)

    def test_class_c_hmac_validity_and_tampering(self):
        mapping = make_mapping(evidence_class=EvidenceClass.C_LOCAL_HMAC)
        raw = seal(mapping, hmac_key=self.local_key)
        self.assertEqual(run(raw, trust=self.trust).outcome, Outcome.ACCEPT_FOR_SYNTHETIC_TEST)
        obj = json.loads(raw); obj["payload"]["equity"] = "999.00"; obj["content_hash"] = content_digest(obj)
        changed = run(canonical_json(obj), trust=self.trust)
        self.assertIn(FailureCode.HMAC_INVALID, changed.failed_checks)

    def test_local_hmac_key_rotation_retired_key_verifies_but_revoked_fails(self):
        mapping = make_mapping(evidence_class=EvidenceClass.C_LOCAL_HMAC)
        raw = seal(mapping, hmac_key=self.local_key)
        retired = replace(self.trust.hmac_keys[0], status="RETIRED")
        self.assertEqual(run(raw, trust=replace(self.trust, hmac_keys=(retired,))).outcome, Outcome.ACCEPT_FOR_SYNTHETIC_TEST)
        revoked = replace(self.trust.hmac_keys[0], status="REVOKED")
        self.assertIn(FailureCode.TRUSTED_KEY_REVOKED, run(raw, trust=replace(self.trust, hmac_keys=(revoked,))).failed_checks)

    def test_class_d_is_never_promoted(self):
        raw = seal(make_mapping(evidence_class=EvidenceClass.D_CALLER))
        self.assertIn(FailureCode.UNTRUSTED_EVIDENCE_CLASS, run(raw, trust=self.trust).failed_checks)

    def test_hmac_is_not_broker_authentication(self):
        raw = seal(make_mapping(evidence_class=EvidenceClass.C_LOCAL_HMAC), hmac_key=self.local_key)
        result = run(raw, trust=self.trust)
        self.assertEqual(result.evidence_class, EvidenceClass.C_LOCAL_HMAC)
        self.assertNotEqual(result.evidence_class, EvidenceClass.A_BROKER_CRYPTOGRAPHIC)


if __name__ == "__main__": unittest.main()
