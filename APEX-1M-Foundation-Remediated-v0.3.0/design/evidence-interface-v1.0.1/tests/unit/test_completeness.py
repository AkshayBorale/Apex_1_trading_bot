import copy
import hashlib
import json
import unittest
from evidence_interface.canonicalization import canonical_json
from evidence_interface.enums import FailureCode, Outcome
from evidence_interface.validation import validate_evidence
from tests.support import NOW, create_test_keys, expected, initial_prior, make_mapping, registry, seal


def finish(mapping):
    for page in mapping["completion_metadata"]["pages"]:
        page["content_hash"] = ""
        page["content_hash"] = hashlib.sha256(canonical_json({k: v for k, v in page.items() if k != "content_hash"})).hexdigest()
    pages = mapping["completion_metadata"]["pages"]
    meta = mapping["completion_metadata"]
    meta["page_ids"] = [p["page_id"] for p in pages]
    meta["page_sequences"] = [p["sequence"] for p in pages]
    meta["cursors"] = ([pages[0]["cursor_in"]] + [p["cursor_out"] for p in pages]) if pages else ["EMPTY"]
    meta["received_page_count"] = len(pages)
    return seal(mapping)


def validate(raw, kind="account_snapshot"):
    _, _, trust = create_test_keys()
    return validate_evidence(raw, expected_identity=expected(kind), policy_registry=registry(), policy_version="offline-synthetic-v1", prior_state=initial_prior(kind), trust_material=trust, now=NOW)


class CompletenessTests(unittest.TestCase):
    def test_complete_single_page_accepted(self):
        self.assertEqual(validate(seal(make_mapping())).outcome, Outcome.ACCEPT_FOR_SYNTHETIC_TEST)

    def test_complete_multi_page_cursor_and_coverage_accepted(self):
        m = make_mapping("position_snapshot")
        records = m["payload"]["positions"]
        first = {"page_id": "page-1", "sequence": 1, "cursor_in": "START", "cursor_out": "MID", "record_count": 0, "record_ids": [], "covered_start": "2026-01-05T11:59:00.000000Z", "covered_end": "2026-01-05T11:59:30.000000Z", "content_hash": ""}
        second = {"page_id": "page-2", "sequence": 2, "cursor_in": "MID", "cursor_out": "END", "record_count": len(records), "record_ids": [r["record_id"] for r in records], "covered_start": "2026-01-05T11:59:30.000000Z", "covered_end": "2026-01-05T12:00:00.000000Z", "content_hash": ""}
        m["completion_metadata"].update(expected_page_count=2, received_page_count=2, pages=[first, second])
        m["pagination_metadata"].update(expected_page_count=2, received_page_count=2)
        self.assertEqual(validate(finish(m), "position_snapshot").outcome, Outcome.ACCEPT_FOR_SYNTHETIC_TEST)

    def test_missing_page_fails(self):
        m = make_mapping(); m["completion_metadata"]["expected_page_count"] = 2; m["pagination_metadata"]["expected_page_count"] = 2
        result = validate(seal(m))
        self.assertIn(FailureCode.MISSING_PAGE, result.failed_checks)

    def test_duplicate_page_and_sequence_fail(self):
        m = make_mapping()
        page = copy.deepcopy(m["completion_metadata"]["pages"][0]); page["sequence"] = 2
        m["completion_metadata"]["pages"].append(page); m["completion_metadata"]["expected_page_count"] = 2
        m["pagination_metadata"]["expected_page_count"] = 2
        result = validate(finish(m))
        self.assertIn(FailureCode.DUPLICATE_PAGE, result.failed_checks)

    def test_cursor_discontinuity_fails(self):
        m = make_mapping()
        m["completion_metadata"]["pages"][0]["cursor_out"] = "OTHER"
        result = validate(finish(m))
        self.assertIn(FailureCode.INVALID_CURSOR_CONTINUITY, result.failed_checks)

    def test_record_count_and_duplicate_record_fail(self):
        m = make_mapping(); m["completion_metadata"]["record_count"] = 2
        self.assertIn(FailureCode.RECORD_COUNT_MISMATCH, validate(seal(m)).failed_checks)
        m = make_mapping("position_snapshot")
        p = m["completion_metadata"]["pages"][0]
        p["record_ids"] = ["position-1", "position-1"]; p["record_count"] = 2
        m["completion_metadata"]["record_ids"] = ["position-1", "position-1"]
        m["completion_metadata"]["record_count"] = 2
        m["record_count"] = 2; m["record_ids"] = ["position-1", "position-1"]
        result = validate(finish(m))
        self.assertTrue({FailureCode.DUPLICATE_RECORD, FailureCode.RECORD_COUNT_MISMATCH}.intersection(result.failed_checks))

    def test_missing_completion_marker_and_capture_binding_fail(self):
        m = make_mapping(); m["completion_metadata"]["completion_marker"] = "done"
        self.assertIn(FailureCode.INCOMPLETE_CAPTURE, validate(seal(m)).failed_checks)
        m = make_mapping(); m["completion_metadata"]["capture_id"] = "other"
        self.assertIn(FailureCode.INCOMPLETE_CAPTURE, validate(seal(m)).failed_checks)

    def test_query_window_gap_and_overlap_fail(self):
        m = make_mapping("position_snapshot")
        records = m["payload"]["positions"]
        pages = [
            {"page_id": "p1", "sequence": 1, "cursor_in": "START", "cursor_out": "M", "record_count": 0, "record_ids": [], "covered_start": "2026-01-05T11:59:00.000000Z", "covered_end": "2026-01-05T11:59:31.000000Z", "content_hash": ""},
            {"page_id": "p2", "sequence": 2, "cursor_in": "M", "cursor_out": "END", "record_count": 1, "record_ids": [records[0]["record_id"]], "covered_start": "2026-01-05T11:59:30.000000Z", "covered_end": "2026-01-05T12:00:00.000000Z", "content_hash": ""}]
        m["completion_metadata"].update(expected_page_count=2, received_page_count=2, pages=pages); m["pagination_metadata"].update(expected_page_count=2, received_page_count=2)
        self.assertIn(FailureCode.INCOMPLETE_CAPTURE, validate(finish(m)).failed_checks)

    def test_empty_result_requires_explicit_complete_page(self):
        m = make_mapping("position_snapshot", payload={"positions": []})
        self.assertEqual(validate(seal(m), "position_snapshot").outcome, Outcome.ACCEPT_FOR_SYNTHETIC_TEST)
        m["completion_metadata"]["completion_marker"] = ""
        self.assertIn(FailureCode.INCOMPLETE_CAPTURE, validate(seal(m)).failed_checks)

    def test_page_digest_modification_fails(self):
        m = make_mapping(); m["completion_metadata"]["pages"][0]["record_count"] = 99
        result = validate(seal(m))
        self.assertIn(FailureCode.CONTENT_HASH_MISMATCH, result.failed_checks)


if __name__ == "__main__": unittest.main()
