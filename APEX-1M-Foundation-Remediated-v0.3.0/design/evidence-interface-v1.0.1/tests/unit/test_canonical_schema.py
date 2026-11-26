import json
import math
import unittest
from datetime import datetime
from evidence_interface.canonicalization import CanonicalizationError, canonical_json, format_timestamp, parse_json, parse_timestamp
from evidence_interface.schema import parse_envelope
from tests.support import make_mapping, seal, registry, create_test_keys


class CanonicalSchemaTests(unittest.TestCase):
    def test_sorted_keys_and_whitespace_are_deterministic(self):
        self.assertEqual(canonical_json({"b": 2, "a": 1}), canonical_json({"a": 1, "b": 2}))
        self.assertEqual(canonical_json({"a": [1, "x"]}), b'{"a":[1,"x"]}')

    def test_duplicate_json_key_rejected(self):
        with self.assertRaises(CanonicalizationError) as e:
            parse_json(b'{"x":1,"x":2}', max_bytes=100, max_depth=3, max_string_length=20)
        self.assertEqual(e.exception.code, "DUPLICATE_JSON_KEY")

    def test_invalid_utf8_rejected(self):
        with self.assertRaises(CanonicalizationError) as e:
            parse_json(b'{"x":"\xff"}', max_bytes=100, max_depth=3, max_string_length=20)
        self.assertEqual(e.exception.code, "INVALID_ENCODING")

    def test_nan_and_infinity_rejected(self):
        for raw in (b'{"x":NaN}', b'{"x":Infinity}', b'{"x":-Infinity}', b'{"x":1.0}'):
            with self.subTest(raw=raw), self.assertRaises(CanonicalizationError):
                parse_json(raw, max_bytes=100, max_depth=3, max_string_length=20)

    def test_floats_and_non_nfc_text_rejected_without_normalization(self):
        with self.assertRaises(CanonicalizationError): canonical_json({"x": 1.25})
        with self.assertRaises(CanonicalizationError): canonical_json({"x": "e\u0301"})

    def test_timestamp_requires_aware_canonical_utc(self):
        with self.assertRaises(CanonicalizationError): format_timestamp(datetime(2026, 1, 1))
        with self.assertRaises(CanonicalizationError): parse_timestamp("2026-01-01T00:00:00Z")
        self.assertEqual(format_timestamp(parse_timestamp("2026-01-01T00:00:00.000000Z")), "2026-01-01T00:00:00.000000Z")

    def test_payload_size_depth_string_and_integer_limits(self):
        bad = [b'{"x":"123456"}', b'{"x":[[[[0]]]]}', b'{"x":9223372036854775808}']
        with self.assertRaises(CanonicalizationError): parse_json(bad[0], max_bytes=100, max_depth=3, max_string_length=5)
        with self.assertRaises(CanonicalizationError): parse_json(bad[1], max_bytes=100, max_depth=3, max_string_length=10)
        with self.assertRaises(CanonicalizationError): parse_json(bad[2], max_bytes=100, max_depth=3, max_string_length=10)
        with self.assertRaises(CanonicalizationError): parse_json(b'{"x":1}', max_bytes=5, max_depth=3, max_string_length=10)

    def test_unknown_field_and_wrong_schema_version_rejected(self):
        mapping = make_mapping()
        mapping["unexpected"] = "meaning-changing-field"
        env, failures = parse_envelope(seal(mapping), registry().get("offline-synthetic-v1"))
        self.assertIsNone(env); self.assertIn("INVALID_SCHEMA", failures)
        mapping = make_mapping(); mapping["schema_version"] = "99"
        env, failures = parse_envelope(seal(mapping), registry().get("offline-synthetic-v1"))
        self.assertIsNone(env); self.assertIn("UNSUPPORTED_SCHEMA_VERSION", failures)

    def test_all_seven_surface_schemas_are_strictly_parsed(self):
        from tests.support import base_payload
        for kind in ("account_snapshot", "position_snapshot", "deal_history", "market_tick", "completed_m1_bar", "symbol_properties", "fx_conversion"):
            mapping = make_mapping(kind)
            raw = seal(mapping)
            env, failures = parse_envelope(raw, registry().get("offline-synthetic-v1"))
            with self.subTest(kind=kind):
                self.assertIsNotNone(env, failures)

    def test_immutable_model_uses_only_strings_for_exact_decimal_payload(self):
        mapping = make_mapping()
        mapping["payload"]["equity"] = 1000.0
        with self.assertRaises(CanonicalizationError): seal(mapping)


if __name__ == "__main__": unittest.main()
