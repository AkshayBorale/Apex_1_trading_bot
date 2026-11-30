"""R-02: strict Decimal volume contract for position and deal evidence."""
import copy
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from evidence_interface.canonicalization import canonical_json
from evidence_interface.enums import FailureCode
from evidence_interface.hashing import content_digest
from evidence_interface.policy import reference_policy
from evidence_interface.replay import ReplayStore
from evidence_interface.schema import parse_envelope
from evidence_interface.validation import validate_evidence, validate_and_consume_evidence
from tests.support import NOW, MemoryAnchor, create_test_keys, expected, initial_prior, make_mapping, registry, seal, synthetic_ready, set_test_clock

HERE=Path(__file__).resolve().parents[2]
VALID="0.00000001"
BAD=("0","-0.1","-1","0.000000001","1000000.01","1e999","NaN","Infinity","-Infinity",True,False,None,"0.1x")


def raw_with_volume(kind,value):
    mapping=make_mapping(kind)
    collection="positions" if kind=="position_snapshot" else "deals"
    mapping["payload"][collection][0]["volume"]=value
    return mapping


class VolumeValidationTests(unittest.TestCase):
    def validate(self,kind,value):
        mapping=raw_with_volume(kind,value)
        try:
            raw=seal(mapping)
        except Exception:
            raw=json.dumps(mapping,separators=(",",":"),allow_nan=True).encode("utf-8")
        _,_,trust=create_test_keys()
        set_test_clock(NOW)
        return validate_evidence(raw,expected_identity=expected(kind),policy_registry=registry(),
            policy_version="offline-synthetic-v1",prior_state=initial_prior(kind),trust_material=trust)

    def test_positive_valid_and_smallest_supported_position_and_deal_volume(self):
        for kind in ("position_snapshot","deal_history"):
            with self.subTest(kind=kind):
                self.assertTrue(self.validate(kind,"0.1").accepted)
                self.assertTrue(self.validate(kind,VALID).accepted)
                self.assertTrue(self.validate(kind,"1000000").accepted)

    def test_invalid_volume_values_rejected_with_stable_volume_code(self):
        for kind in ("position_snapshot","deal_history"):
            expected_code=FailureCode.INVALID_POSITION_VOLUME if kind=="position_snapshot" else FailureCode.INVALID_DEAL_VOLUME
            for value in BAD:
                with self.subTest(kind=kind,value=repr(value)):
                    result=self.validate(kind,value)
                    self.assertFalse(result.accepted)
                    self.assertIn(expected_code,result.failed_checks)

    def test_nonfinite_json_numbers_are_rejected_as_noncanonical_input(self):
        for kind in ("position_snapshot","deal_history"):
            for value in (float("nan"),float("inf"),float("-inf")):
                with self.subTest(kind=kind,value=value):
                    result=self.validate(kind,value)
                    self.assertFalse(result.accepted)
                    self.assertIn(FailureCode.INVALID_SCHEMA,result.failed_checks)

    def test_manual_envelope_construction_cannot_bypass_volume_check_at_storage_boundary(self):
        from evidence_interface.models import EvidenceEnvelope
        from evidence_interface.provenance import envelope_to_mapping
        with tempfile.TemporaryDirectory(prefix="volume-store-",dir=str(HERE/"reports")) as td:
            db=Path(td)/"v.sqlite"; cp=Path(td)/"v.json"; anchor=MemoryAnchor()
            store=synthetic_ready(ReplayStore.initialize_synthetic_test_store(db,cp,anchor=anchor))
            original,_=parse_envelope(seal(make_mapping("position_snapshot")),reference_policy())
            mapping=envelope_to_mapping(original)
            mapping["payload"]["positions"][0]["volume"]="0"
            mapping["content_hash"]=content_digest(mapping)
            forged=replace(original,payload_json=canonical_json(mapping["payload"]).decode("utf-8"),content_hash=mapping["content_hash"])
            _, _, trust = create_test_keys()
            wire = canonical_json(envelope_to_mapping(forged))
            result = validate_and_consume_evidence(wire, expected_identity=expected(kind="position_snapshot", capture=forged.capture_id),
                policy_registry=registry(), policy_version="offline-synthetic-v1", replay_store=store,
                trust_material=trust)
            self.assertFalse(result.accepted)
            self.assertIn(FailureCode.INVALID_POSITION_VOLUME, result.failed_checks)
            self.assertEqual(store.high_watermark(__import__("evidence_interface.sequence", fromlist=["stream_identity"]).stream_identity(forged)),0)


if __name__=="__main__": unittest.main()
