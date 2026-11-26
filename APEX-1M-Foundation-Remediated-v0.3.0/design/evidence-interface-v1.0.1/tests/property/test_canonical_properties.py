"""Deterministic generated checks used because Hypothesis is not installed."""
import copy
import random
import unittest
from evidence_interface.canonicalization import canonical_json
from evidence_interface.hashing import content_digest
from tests.support import make_mapping


class CanonicalPropertyTests(unittest.TestCase):
    def test_generated_mapping_orders_have_identical_serialization(self):
        rng = random.Random(774901)
        for _ in range(80):
            pairs = [("k%03d" % i, rng.randrange(-(2**31), 2**31)) for i in range(20)]
            a = dict(pairs); b = dict(reversed(pairs))
            self.assertEqual(canonical_json(a), canonical_json(b))

    def test_security_relevant_field_changes_change_digest(self):
        base = make_mapping("market_tick")
        mutations = {
            "evidence_id": "evidence-new", "account_id": "account-2", "broker_id": "BrokerOther",
            "server_id": "server-2", "symbol_id": "XAUUSD", "capture_id": "capture-new",
            "sequence_number": 2, "high_watermark": 2,
            "capture_timestamp": "2026-01-05T12:00:01.000000Z",
            "source_timestamp": "2026-01-05T11:59:59.000000Z", "broker_trade_date": "2026-01-06",
            "surface_id": "completed_m1_bar", "record_ids": ["record-2"],
            "payload": {"bid": "1.2", "ask": "1.3", "last": "1.25", "quote_currency": "USD"},
            "query_window_start": "2026-01-05T11:58:00.000000Z",
            "completion_metadata": {"changed": True},
            "validation_context": {"changed": True},
        }
        original = content_digest(base)
        for field, value in mutations.items():
            changed = copy.deepcopy(base); changed[field] = value
            with self.subTest(field=field): self.assertNotEqual(original, content_digest(changed))

    def test_record_order_is_semantically_significant(self):
        base = make_mapping("position_snapshot")
        record = copy.deepcopy(base["payload"]["positions"][0]); record["record_id"] = "position-2"
        base["payload"]["positions"].append(record); base["record_ids"].append("position-2")
        base["record_count"] = 2
        base["completion_metadata"]["record_ids"].append("position-2"); base["completion_metadata"]["record_count"] = 2
        base["completion_metadata"]["pages"][0]["record_ids"].append("position-2"); base["completion_metadata"]["pages"][0]["record_count"] = 2
        a = content_digest(base)
        base["payload"]["positions"].reverse(); base["record_ids"].reverse()
        base["completion_metadata"]["record_ids"].reverse(); base["completion_metadata"]["pages"][0]["record_ids"].reverse()
        self.assertNotEqual(a, content_digest(base))


if __name__ == "__main__": unittest.main()
