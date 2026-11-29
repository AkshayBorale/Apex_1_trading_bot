"""R-01/R-05: persisted state never changes on forged or unauthorized recovery."""
import base64
import tempfile
import unittest
from unittest.mock import patch
from dataclasses import replace
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from evidence_interface.enums import FailureCode, RecoveryState
from evidence_interface.recovery import (RecoveryAuthorizationContext, RecoveryTrustConfiguration,
    RecoveryController, TrustedRecoveryKey, TRANSITIONS, canonical_permit_bytes)
from evidence_interface.replay import ReplayStore
from tests.support import NOW, MemoryAnchor, recovery_context, recovery_signer, signed_recovery_permit

HERE=Path(__file__).resolve().parents[2]


class RecoveryAuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="r01-recovery-",dir=str(HERE/"reports"))
        self.db=Path(self.temp.name)/"recovery.sqlite"; self.cp=Path(self.temp.name)/"recovery.checkpoint.json"
        self.anchor=MemoryAnchor(); self.store=ReplayStore.initialize_synthetic_test_store(self.db,self.cp,anchor=self.anchor)
        self.private,self.trust=recovery_signer()
        self.store.transition_recovery(RecoveryState.RECOVERY_REQUIRED)
        self.store.transition_recovery(RecoveryState.RECOVERY_IN_PROGRESS)

    def tearDown(self): self.temp.cleanup()

    def permit(self, target=RecoveryState.RECOVERY_VERIFIED, **kwargs):
        return signed_recovery_permit(self.store,self.private,target_state=target,
            nonce=kwargs.pop("nonce","nonce-r01-%d"%id(kwargs)),permit_id=kwargs.pop("permit_id","permit-r01-%d"%id(kwargs)),**kwargs)

    def state_after_restart(self):
        return ReplayStore(self.db,self.cp,anchor=self.anchor).recovery_state()

    def assert_rejected_unchanged(self, permit, context=None, expected=None):
        old=self.store.recovery_state()
        failure=self.store.transition_recovery(RecoveryState.RECOVERY_VERIFIED,permit=permit,authorization=context or recovery_context(self.trust))
        self.assertIsNotNone(failure)
        if expected is not None: self.assertEqual(failure,expected)
        self.assertEqual(self.state_after_restart(),old)

    def test_module_token_attack_and_forged_permit_do_not_transition_persisted_state(self):
        from evidence_interface import recovery
        self.assertFalse(hasattr(recovery,"_PERMIT_TOKEN"))
        with self.assertRaises(TypeError):
            recovery.RecoveryPermit("permit-1","1","issuer","key","RECOVERY_VERIFIED","scope","session","ref",
                "2026-01-05T11:59:00.000000Z","2026-01-05T11:59:00.000000Z","2026-01-05T12:05:00.000000Z",
                "nonce-1","Ed25519","", "a"*64,0, _token=object())
        uninitialized=object.__new__(recovery.RecoveryPermit)
        self.assert_rejected_unchanged(uninitialized,expected=FailureCode.RECOVERY_SIGNATURE_MISSING)
        forged=self.permit(signature=b"x"*64)
        self.assert_rejected_unchanged(forged,expected=FailureCode.RECOVERY_SIGNATURE_INVALID)

    def test_required_signature_mutations_and_scope_bindings_fail_closed(self):
        valid=self.permit()
        mutations=[
            (replace(valid,signature=""),None,FailureCode.RECOVERY_SIGNATURE_MISSING),
            (replace(valid,signature=base64.b64encode(b"x"*64).decode()),None,FailureCode.RECOVERY_SIGNATURE_INVALID),
            (replace(valid,target_state=RecoveryState.READY.value),None,FailureCode.RECOVERY_SCOPE_MISMATCH),
            (replace(valid,issuer_id="other-issuer"),None,FailureCode.RECOVERY_ISSUER_MISMATCH),
            (replace(valid,key_id="unknown-key"),None,FailureCode.RECOVERY_KEY_UNKNOWN),
            (replace(valid,scope="other-scope"),None,FailureCode.RECOVERY_SCOPE_MISMATCH),
            (replace(valid,recovery_session_id="other-session"),None,FailureCode.RECOVERY_SESSION_MISMATCH),
            (replace(valid,evidence_reference="other-ref"),None,FailureCode.RECOVERY_SCOPE_MISMATCH),
            (replace(valid,signature_algorithm="HMAC-SHA256"),None,FailureCode.RECOVERY_SIGNATURE_INVALID),
            (replace(valid,permit_id="different-permit"),None,FailureCode.RECOVERY_SIGNATURE_INVALID),
            (replace(valid,nonce="different-nonce"),None,FailureCode.RECOVERY_SIGNATURE_INVALID),
            (replace(valid,issued_at="2026-01-05T11:58:00.000000Z"),None,FailureCode.RECOVERY_SIGNATURE_INVALID),
            (replace(valid,not_before="2026-01-05T11:58:00.000000Z"),None,FailureCode.RECOVERY_SIGNATURE_INVALID),
            (replace(valid,expires_at="2026-01-05T12:06:00.000000Z"),None,FailureCode.RECOVERY_SIGNATURE_INVALID),
        ]
        for permit,context,code in mutations:
            with self.subTest(code=code): self.assert_rejected_unchanged(permit,context,code)

    def test_time_and_database_bindings_fail_closed(self):
        expired=self.permit(expires_at="2026-01-05T11:59:59.000000Z")
        not_yet=self.permit(nonce="nonce-future",permit_id="permit-future",not_before="2026-01-05T12:01:00.000000Z",expires_at="2026-01-05T12:05:00.000000Z")
        olddb=self.permit(nonce="nonce-db",permit_id="permit-db",database_sha256="0"*64)
        oldhigh=self.permit(nonce="nonce-high",permit_id="permit-high",high_watermark=17)
        for permit,code in ((expired,FailureCode.RECOVERY_PERMIT_EXPIRED),(not_yet,FailureCode.RECOVERY_PERMIT_NOT_YET_VALID),
                            (olddb,FailureCode.RECOVERY_SCOPE_MISMATCH),(oldhigh,FailureCode.RECOVERY_SCOPE_MISMATCH)):
            with self.subTest(code=code): self.assert_rejected_unchanged(permit,expected=code)


    def test_recovery_authorization_uses_trusted_clock_and_fails_closed_when_unavailable(self):
        permit = self.permit()
        context = recovery_context(self.trust)
        self.assertFalse(hasattr(context, "validation_time"))
        old_state = self.store.recovery_state()
        before_digest = self.store._database_digest()
        before_checkpoint = self.cp.read_bytes()
        before_anchor = self.anchor.read()
        with patch("evidence_interface.clock._CLOCK_AUTHORITY", None):
            failure = self.store.transition_recovery(
                RecoveryState.RECOVERY_VERIFIED, permit=permit, authorization=context
            )
        self.assertEqual(failure, FailureCode.CLOCK_UNTRUSTED)
        self.assertEqual(self.state_after_restart(), old_state)
        self.assertEqual(self.store._database_digest(), before_digest)
        self.assertEqual(self.cp.read_bytes(), before_checkpoint)
        self.assertEqual(self.anchor.read(), before_anchor)

    def test_trusted_key_cannot_sign_for_another_issuer_even_when_signature_is_valid(self):
        permit=self.permit(issuer="attacker-issuer")
        self.assert_rejected_unchanged(permit,expected=FailureCode.RECOVERY_ISSUER_MISMATCH)

    def test_untrusted_issuer_matching_context_is_rejected(self):
        permit = self.permit(issuer="missing-issuer")
        context = recovery_context(self.trust, issuer="missing-issuer")
        self.assert_rejected_unchanged(
            permit, context, FailureCode.RECOVERY_ISSUER_MISMATCH)

    def test_invalid_permit_timestamp_serialization_is_rejected_without_state_change(self):
        permit=replace(self.permit(),issued_at="2026-01-05 11:59:00")
        self.assert_rejected_unchanged(permit,expected=FailureCode.RECOVERY_SIGNATURE_INVALID)

    def test_unknown_issuer_and_wrong_trusted_public_key_fail(self):
        permit=self.permit()
        other_private,wrong_trust=recovery_signer()
        wrong_ctx=recovery_context(wrong_trust)
        self.assert_rejected_unchanged(permit,wrong_ctx,FailureCode.RECOVERY_SIGNATURE_INVALID)
        unknown_ctx=recovery_context(self.trust,issuer="missing-issuer")
        self.assert_rejected_unchanged(permit,unknown_ctx,FailureCode.RECOVERY_ISSUER_MISMATCH)
        self.assertIsNotNone(other_private)

    def test_replayed_nonce_and_reused_permit_are_persistently_rejected(self):
        first=self.permit()
        auth=recovery_context(self.trust)
        self.assertIsNone(self.store.transition_recovery(RecoveryState.RECOVERY_VERIFIED,permit=first,authorization=auth))
        self.assertEqual(self.state_after_restart(),RecoveryState.RECOVERY_VERIFIED)
        ready=self.permit(target=RecoveryState.READY,nonce=first.nonce,permit_id="permit-reuse",evidence_reference="proof-1")
        failure=self.store.transition_recovery(RecoveryState.READY,permit=ready,authorization=auth)
        self.assertEqual(failure,FailureCode.RECOVERY_NONCE_REPLAY)
        self.assertEqual(self.state_after_restart(),RecoveryState.RECOVERY_VERIFIED)
        failure=self.store.transition_recovery(RecoveryState.READY,permit=first,authorization=auth)
        self.assertIsNotNone(failure)
        self.assertEqual(self.state_after_restart(),RecoveryState.RECOVERY_VERIFIED)

    def test_signed_verified_then_ready_requires_distinct_scoped_permits(self):
        verified=self.permit()
        auth=recovery_context(self.trust)
        self.assertIsNone(self.store.transition_recovery(RecoveryState.RECOVERY_VERIFIED,permit=verified,authorization=auth))
        self.store=ReplayStore(self.db,self.cp,anchor=self.anchor)
        ready=self.permit(target=RecoveryState.READY,nonce="nonce-ready",permit_id="permit-ready")
        self.assertIsNone(self.store.transition_recovery(RecoveryState.READY,permit=ready,authorization=auth))
        self.assertEqual(self.state_after_restart(),RecoveryState.READY)

    def test_recovery_without_authorization_never_changes_persisted_state(self):
        prior=self.state_after_restart()
        failure=self.store.transition_recovery(RecoveryState.RECOVERY_VERIFIED)
        self.assertEqual(failure,FailureCode.RECOVERY_SIGNATURE_MISSING)
        self.assertEqual(self.state_after_restart(),prior)

    def test_invalid_transition_remains_rejected(self):
        state=RecoveryController(RecoveryState.REJECTED)
        self.assertEqual(state.transition(RecoveryState.VALIDATED),FailureCode.RECOVERY_REQUIRED)
        self.assertEqual(state.state,RecoveryState.REJECTED)


class RecoveryKeyRegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="r05-recovery-",dir=str(HERE/"reports"))
        self.db=Path(self.temp.name)/"recovery.sqlite"; self.cp=Path(self.temp.name)/"recovery.checkpoint.json"
        self.anchor=MemoryAnchor(); self.store=ReplayStore.initialize_synthetic_test_store(self.db,self.cp,anchor=self.anchor)
        self.store.transition_recovery(RecoveryState.RECOVERY_REQUIRED); self.store.transition_recovery(RecoveryState.RECOVERY_IN_PROGRESS)
        self.private,self.trust=recovery_signer()
    def tearDown(self): self.temp.cleanup()
    def assert_key_rejected(self, trust, permit=None, context_issuer="reviewer-synthetic", key_id="synthetic-recovery-key", expected=None):
        p=permit or signed_recovery_permit(self.store,self.private,target_state=RecoveryState.RECOVERY_VERIFIED,nonce="nonce-key-"+str(id(trust)),permit_id="permit-key-"+str(id(trust)))
        ctx=recovery_context(trust,issuer=context_issuer,key_id=key_id)
        old=self.store.recovery_state(); failure=self.store.transition_recovery(RecoveryState.RECOVERY_VERIFIED,permit=p,authorization=ctx)
        self.assertIsNotNone(failure)
        if expected: self.assertEqual(failure,expected)
        self.assertEqual(ReplayStore(self.db,self.cp,anchor=self.anchor).recovery_state(),old)
        return failure
    def test_issuer_key_unknown_revoked_disabled_purpose_and_duplicate_ids(self):
        from evidence_interface.recovery import RecoveryTrustConfiguration
        key=self.trust.keys[0]
        self.assert_key_rejected(RecoveryTrustConfiguration(()),expected=FailureCode.RECOVERY_ISSUER_MISMATCH)
        self.assert_key_rejected(self.trust,key_id="unknown-key",expected=FailureCode.RECOVERY_KEY_UNKNOWN)
        for changed,code in ((replace(key,key_status="REVOKED"),FailureCode.RECOVERY_KEY_REVOKED),
                             (replace(key,key_status="DISABLED"),FailureCode.RECOVERY_KEY_DISABLED),
                             (replace(key,allowed_purposes=("OTHER",)),FailureCode.RECOVERY_KEY_PURPOSE_INVALID)):
            from evidence_interface.recovery import RecoveryTrustConfiguration
            self.assert_key_rejected(RecoveryTrustConfiguration((changed,)),expected=code)
        from evidence_interface.recovery import RecoveryTrustConfiguration
        with self.assertRaises(ValueError): RecoveryTrustConfiguration((key,key))

    def test_key_validity_and_permit_validity_windows_are_independent(self):
        from evidence_interface.recovery import RecoveryTrustConfiguration
        key=self.trust.keys[0]
        checks=[
            (replace(key,valid_from="2026-01-06T00:00:00.000000Z"),None,FailureCode.RECOVERY_KEY_NOT_YET_VALID),
            (replace(key,valid_until="2026-01-05T11:00:00.000000Z"),None,FailureCode.RECOVERY_KEY_EXPIRED),
            (replace(key,valid_from="2026-01-04T00:00:00.000000Z"),"2026-01-03T23:59:00.000000Z",FailureCode.RECOVERY_KEY_NOT_YET_VALID),
            (replace(key,valid_until="2026-01-05T11:00:00.000000Z"),"2026-01-05T11:30:00.000000Z",FailureCode.RECOVERY_KEY_EXPIRED),
        ]
        for changed,issued,code in checks:
            trust=RecoveryTrustConfiguration((changed,))
            kwargs={} if issued is None else {"issued_at":issued}
            permit=signed_recovery_permit(self.store,self.private,target_state=RecoveryState.RECOVERY_VERIFIED,
                nonce="nonce-validity-"+str(id(changed))+str(issued),permit_id="permit-validity-"+str(id(changed))+str(issued),**kwargs)
            self.assert_key_rejected(trust,permit=permit,expected=code)

    def test_key_rotation_does_not_auto_trust_or_revive_old_key(self):
        from evidence_interface.recovery import RecoveryTrustConfiguration
        key=self.trust.keys[0]
        other=Ed25519PrivateKey.generate(); pub=other.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)
        rotated=TrustedRecoveryKey(key.issuer_id,"recovery-key-2",pub,"Ed25519",key.valid_from,key.valid_until)
        self.assert_key_rejected(RecoveryTrustConfiguration((rotated,)),expected=FailureCode.RECOVERY_KEY_UNKNOWN)
        revoked=replace(key,key_status="REVOKED",revoked_at="2026-01-04T00:00:00.000000Z")
        self.assert_key_rejected(RecoveryTrustConfiguration((revoked,)),expected=FailureCode.RECOVERY_KEY_REVOKED)


    def test_key_validity_window_before_valid_from(self):
        """Test that keys with valid_from in the future are rejected.
        This test must fail if the now < key_from check is bypassed.
        Retained as a dedicated gate-enforcement test alongside
        test_key_validity_and_permit_validity_windows_are_independent, which covers
        four distinct validity-window scenarios (future valid_from, expired valid_until,
        issued-before-valid_from and issued-after-valid_until) but does not assert the
        RECOVERY_KEY_NOT_YET_VALID failure as a standalone failure condition.
        Both tests are independent: this one exercises the gate alone to give mutation
        probes a single-target failure surface."""
        from dataclasses import replace
        from evidence_interface.recovery import RecoveryTrustConfiguration
        from tests.recovery.test_recovery_state_machine import FailureCode
        key = self.trust.keys[0]
        key_future = replace(key, valid_from="2026-01-06T00:00:00.000000Z")
        trust = RecoveryTrustConfiguration((key_future,))
        # Use assert_key_rejected which is defined in this class
        # Create a permit using signed_recovery_permit
        from tests.support import signed_recovery_permit
        permit = signed_recovery_permit(self.store, self.private, target_state=RecoveryState.RECOVERY_VERIFIED,
            nonce="nonce-validity-future", permit_id="permit-validity-future")
        # Validate with the future key - should fail with RECOVERY_KEY_NOT_YET_VALID
        ctx = recovery_context(trust, issuer="reviewer-synthetic", key_id="synthetic-recovery-key")
        old_state = self.store.recovery_state()
        failure = self.store.transition_recovery(RecoveryState.RECOVERY_VERIFIED, permit=permit, authorization=ctx)
        new_state = self.store.recovery_state()
        # Key with future valid_from should be rejected
        self.assertIsNotNone(failure)
        self.assertEqual(failure, FailureCode.RECOVERY_KEY_NOT_YET_VALID)
        # State should not change
        self.assertEqual(new_state, old_state)

if __name__ == "__main__":
    unittest.main()