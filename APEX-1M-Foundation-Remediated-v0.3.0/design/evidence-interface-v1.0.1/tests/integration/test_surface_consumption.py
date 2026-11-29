import unittest
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from evidence_interface.enums import FailureCode, Outcome
from evidence_interface.schema import parse_envelope
from evidence_interface.validation import validate_bundle, validate_evidence
from tests.support import NOW, MemoryAnchor, create_test_keys, expected, initial_prior, make_mapping, registry, seal, synthetic_ready, set_test_clock
from evidence_interface.replay import ReplayStore
from evidence_interface.validation import validate_and_consume_evidence

HERE = Path(__file__).resolve().parents[2]


class SurfaceConsumptionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, _, cls.trust = create_test_keys(); cls.policies = registry()

    def check(self, kind, mapping=None, expected_context=None):
        raw = seal(mapping or make_mapping(kind))
        return validate_evidence(raw, expected_identity=expected_context or expected(kind),
            policy_registry=self.policies, policy_version="offline-synthetic-v1", prior_state=initial_prior(kind), trust_material=self.trust)

    def test_each_required_surface_validates_its_own_schema_and_freshness(self):
        for kind in ("account_snapshot", "position_snapshot", "deal_history", "market_tick", "completed_m1_bar", "symbol_properties", "fx_conversion"):
            with self.subTest(surface=kind): self.assertEqual(self.check(kind).outcome, Outcome.ACCEPT_FOR_SYNTHETIC_TEST)

    def test_position_and_deal_history_cannot_be_substituted(self):
        result = self.check("position_snapshot", expected_context=expected("deal_history"))
        self.assertIn(FailureCode.SURFACE_MISMATCH, result.failed_checks)
        result = self.check("deal_history", expected_context=expected("position_snapshot"))
        self.assertIn(FailureCode.SURFACE_MISMATCH, result.failed_checks)

    def test_tick_and_completed_bar_cannot_be_substituted(self):
        result = self.check("market_tick", expected_context=expected("completed_m1_bar"))
        self.assertIn(FailureCode.SURFACE_MISMATCH, result.failed_checks)
        result = self.check("completed_m1_bar", expected_context=expected("market_tick"))
        self.assertIn(FailureCode.SURFACE_MISMATCH, result.failed_checks)

    def test_same_capture_bundle_accepts_coherence_but_not_global_authority(self):
        p = self.policies.get("offline-synthetic-v1")
        a, _ = parse_envelope(seal(make_mapping("account_snapshot", capture_id="capture-shared")), p)
        b, _ = parse_envelope(seal(make_mapping("market_tick", capture_id="capture-shared")), p)
        self.assertEqual(validate_bundle((a, b), policy_registry=self.policies, policy_version=p.version), ())
        results = (self.check("account_snapshot"), self.check("market_tick"))
        self.assertTrue(all(r.outcome == Outcome.ACCEPT_FOR_SYNTHETIC_TEST for r in results))

    def test_mixed_capture_bundle_rejected(self):
        p = self.policies.get("offline-synthetic-v1")
        a, _ = parse_envelope(seal(make_mapping("account_snapshot")), p)
        b, _ = parse_envelope(seal(make_mapping("market_tick", capture_id="capture-other")), p)
        self.assertIn(FailureCode.CAPTURE_MISMATCH, validate_bundle((a, b), policy_registry=self.policies, policy_version=p.version))

    def test_policy_is_selected_from_registry_not_envelope_claim(self):
        raw = seal(make_mapping())
        result = validate_evidence(raw, expected_identity=expected(), policy_registry=self.policies,
            policy_version="caller-weakened-policy", prior_state=initial_prior(), trust_material=self.trust, now=NOW)
        self.assertIn(FailureCode.INVALID_CONFIGURATION, result.failed_checks)
        self.assertNotEqual(result.outcome, Outcome.ACCEPT_FOR_SYNTHETIC_TEST)

    def test_success_label_is_synthetic_only_for_every_class(self):
        from evidence_interface.enums import EvidenceClass
        from tests.support import make_mapping
        private, hmac_key, trust = create_test_keys()
        for cls in EvidenceClass:
            m = make_mapping(evidence_class=cls)
            raw = seal(m, signing_private=private if cls == EvidenceClass.A_BROKER_CRYPTOGRAPHIC else None,
                hmac_key=hmac_key if cls == EvidenceClass.C_LOCAL_HMAC else None)
            result = validate_evidence(raw, expected_identity=expected(), policy_registry=registry(allow_synthetic_a=True),
                policy_version="offline-synthetic-v1", prior_state=initial_prior(collector="collector-synthetic" if cls == EvidenceClass.B_TRUSTED_LOCAL else None), trust_material=trust, now=NOW)
            if cls == EvidenceClass.D_CALLER:
                self.assertFalse(result.accepted)
            else:
                self.assertEqual(result.outcome, Outcome.ACCEPT_FOR_SYNTHETIC_TEST)
                self.assertNotEqual(result.outcome.value, "AUTHENTICATED_BROKER_DATA")

    def test_validate_and_consume_persists_before_acceptance_and_rejects_restart_replay(self):
        with tempfile.TemporaryDirectory(prefix="consumer-ledger-", dir=str(HERE / "reports")) as td:
            db=Path(td)/"ledger.sqlite"; cp=Path(td)/"ledger.json"
            anchor=MemoryAnchor(); store=synthetic_ready(ReplayStore.initialize_synthetic_test_store(db,cp,anchor=anchor))
            raw=seal(make_mapping())
            result=validate_and_consume_evidence(raw, expected_identity=expected(), policy_registry=self.policies,
                policy_version="offline-synthetic-v1", replay_store=store, trust_material=self.trust, now=NOW)
            self.assertTrue(result.accepted)
            reopened=ReplayStore(db,cp,anchor=anchor)
            replay=validate_and_consume_evidence(raw, expected_identity=expected(), policy_registry=self.policies,
                policy_version="offline-synthetic-v1", replay_store=reopened, trust_material=self.trust, now=NOW)
            self.assertFalse(replay.accepted)
            self.assertTrue(replay.failed_checks)

    def test_concurrent_validate_and_consume_never_returns_two_acceptances(self):
        with tempfile.TemporaryDirectory(prefix="consumer-race-", dir=str(HERE / "reports")) as td:
            anchor=MemoryAnchor(); store=synthetic_ready(ReplayStore.initialize_synthetic_test_store(Path(td)/"ledger.sqlite",Path(td)/"ledger.json",anchor=anchor))
            raw=seal(make_mapping())
            def submit(_):
                return validate_and_consume_evidence(raw, expected_identity=expected(), policy_registry=self.policies,
                    policy_version="offline-synthetic-v1", replay_store=store, trust_material=self.trust, now=NOW)
            with ThreadPoolExecutor(max_workers=8) as pool: results=list(pool.map(submit, range(8)))
            self.assertEqual(sum(r.accepted for r in results),1)

    def test_next_monotonic_capture_advances_after_persisted_prior_state(self):
        with tempfile.TemporaryDirectory(prefix="consumer-sequence-", dir=str(HERE / "reports")) as td:
            anchor=MemoryAnchor(); store=synthetic_ready(ReplayStore.initialize_synthetic_test_store(Path(td)/"ledger.sqlite",Path(td)/"ledger.json",anchor=anchor))
            first=seal(make_mapping())
            accepted=validate_and_consume_evidence(first, expected_identity=expected(), policy_registry=self.policies,
                policy_version="offline-synthetic-v1", replay_store=store, trust_material=self.trust, now=NOW)
            self.assertTrue(accepted.accepted)
            m=make_mapping(sequence=2,capture_id="capture-2"); m["capture_timestamp"]=m["source_timestamp"]="2026-01-05T12:00:01.000000Z"; m["payload"]["equity"]="1001.00"
            second=seal(m)
            later=datetime(2026,1,5,12,0,1,tzinfo=timezone.utc)
            set_test_clock(later)
            next_result=validate_and_consume_evidence(second, expected_identity=expected(capture="capture-2"),
                policy_registry=self.policies, policy_version="offline-synthetic-v1", replay_store=store,
                trust_material=self.trust)
            self.assertTrue(next_result.accepted, next_result.failed_checks)


if __name__ == "__main__": unittest.main()
