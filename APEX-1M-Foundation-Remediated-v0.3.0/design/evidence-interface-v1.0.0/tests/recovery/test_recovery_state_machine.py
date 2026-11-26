import base64
import tempfile
import unittest
from pathlib import Path
from evidence_interface.canonicalization import canonical_json
from evidence_interface.enums import RecoveryState
from evidence_interface.models import TrustedKey
from evidence_interface.recovery import RecoveryController, TRANSITIONS, verify_recovery_authorization
from evidence_interface.replay import ReplayStore
from tests.support import MemoryAnchor
from evidence_interface.enums import FailureCode

HERE = Path(__file__).resolve().parents[2]


class RecoveryStateMachineTests(unittest.TestCase):
    def setUp(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        self.private = Ed25519PrivateKey.generate()
        public = self.private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        self.key = TrustedKey("ephemeral-test-recovery", "Ed25519", public, "SYNTHETIC_TEST_ONLY", "ACTIVE", "2026-01-01T00:00:00.000000Z", "2027-01-01T00:00:00.000000Z", "reviewer-synthetic")

    def permit(self, signature=None, keys=None, database_sha256="a" * 64, high_watermark=7):
        body = {"transition_id": "transition-1", "database_sha256": database_sha256, "high_watermark": high_watermark,
                "issuer_id": "reviewer-synthetic", "target_state": "RECOVERY_VERIFIED"}
        sig = signature if signature is not None else self.private.sign(canonical_json(body))
        return verify_recovery_authorization(transition_id=body["transition_id"], database_sha256=body["database_sha256"],
            high_watermark=body["high_watermark"], issuer_id=body["issuer_id"], key_id=self.key.key_id,
            signature_b64=base64.b64encode(sig).decode("ascii"), trusted_keys=(self.key,) if keys is None else keys)

    def test_all_unconditional_allowed_edges(self):
        for prior, targets in TRANSITIONS.items():
            for target in targets:
                if target == RecoveryState.RECOVERY_VERIFIED: continue
                if prior == RecoveryState.RECOVERY_VERIFIED and target == RecoveryState.READY: continue
                with self.subTest(prior=prior, target=target):
                    state = RecoveryController(prior)
                    self.assertTrue(state.transition(target))
                    self.assertEqual(state.state, target)

    def test_synthetic_signed_recovery_proof_exercises_proof_gated_path_only(self):
        permit = self.permit()
        self.assertIsNotNone(permit); self.assertEqual(permit.trust_origin, "SYNTHETIC_TEST_ONLY")
        state = RecoveryController(RecoveryState.RECOVERY_IN_PROGRESS)
        self.assertFalse(state.transition(RecoveryState.RECOVERY_VERIFIED))
        self.assertTrue(state.transition(RecoveryState.RECOVERY_VERIFIED, permit=permit))
        self.assertTrue(state.transition(RecoveryState.READY, permit=permit))
        # This is a synthetic state-machine test only; no production recovery root is supplied.

    def test_missing_unknown_revoked_and_invalid_recovery_proof_fail(self):
        self.assertIsNone(self.permit(signature=b"x" * 64))
        self.assertIsNone(self.permit(keys=()))
        revoked = (TrustedKey(self.key.key_id, self.key.algorithm, self.key.key_bytes,
            self.key.trust_origin, "REVOKED", self.key.not_before, self.key.not_after, self.key.issuer_id),)
        self.assertIsNone(self.permit(keys=revoked))

    def test_forbidden_recovery_and_rejection_shortcuts_fail(self):
        rejected = RecoveryController(RecoveryState.REJECTED)
        self.assertFalse(rejected.transition(RecoveryState.VALIDATED))
        locked = RecoveryController(RecoveryState.LOCKED)
        self.assertFalse(locked.transition(RecoveryState.READY))
        recovery = RecoveryController(RecoveryState.RECOVERY_REQUIRED)
        self.assertFalse(recovery.transition(RecoveryState.READY))
        self.assertTrue(recovery.transition(RecoveryState.RECOVERY_IN_PROGRESS))
        self.assertFalse(recovery.transition(RecoveryState.RECOVERY_VERIFIED))

    def test_recovery_state_persists_and_requires_signed_permit(self):
        with tempfile.TemporaryDirectory(prefix="recovery-ledger-", dir=str(HERE / "reports")) as td:
            db=Path(td)/"state.sqlite"; cp=Path(td)/"state.json"
            anchor=MemoryAnchor(); store=ReplayStore.initialize_synthetic_test_store(db,cp,anchor=anchor)
            self.assertEqual(store.recovery_state(), RecoveryState.INITIAL)
            self.assertEqual(store.transition_recovery(RecoveryState.READY), FailureCode.RECOVERY_REQUIRED)
            for state in (RecoveryState.EVIDENCE_PENDING, RecoveryState.VALIDATED, RecoveryState.RECOVERY_REQUIRED, RecoveryState.RECOVERY_IN_PROGRESS):
                self.assertIsNone(store.transition_recovery(state))
                store=ReplayStore(db,cp,anchor=anchor)
                self.assertEqual(store.recovery_state(), state)
            permit=self.permit(database_sha256=store._database_digest(),high_watermark=0)
            self.assertIsNone(store.transition_recovery(RecoveryState.RECOVERY_VERIFIED,permit=permit))
            store=ReplayStore(db,cp,anchor=anchor); self.assertEqual(store.recovery_state(),RecoveryState.RECOVERY_VERIFIED)
            self.assertIsNone(store.transition_recovery(RecoveryState.READY,permit=permit))
            self.assertEqual(ReplayStore(db,cp,anchor=anchor).recovery_state(),RecoveryState.READY)


if __name__ == "__main__": unittest.main()
