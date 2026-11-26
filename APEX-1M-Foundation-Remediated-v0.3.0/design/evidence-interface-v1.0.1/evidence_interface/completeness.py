"""Surface-independent completeness proof over page, cursor and record metadata."""
import json
import hashlib
from .canonicalization import parse_timestamp, canonical_json
from .enums import FailureCode

MARKER = "QUERY_COMPLETE_V1"
PAGE_FIELDS = {"page_id", "sequence", "cursor_in", "cursor_out", "record_count",
               "record_ids", "content_hash", "covered_start", "covered_end"}


def completeness_failures(envelope, policy):
    failures = []
    try:
        meta = json.loads(envelope.completion_metadata_json)
        pagination = json.loads(envelope.pagination_metadata_json) if envelope.pagination_metadata_json is not None else None
    except (TypeError, ValueError):
        return [FailureCode.INCOMPLETE_CAPTURE]
    required = {"expected_page_count", "received_page_count", "page_ids", "page_sequences",
                "cursors", "completion_marker", "capture_id", "record_count", "record_ids",
                "query_window_start", "query_window_end", "pages"}
    if not isinstance(meta, dict) or set(meta) != required:
        return [FailureCode.INCOMPLETE_CAPTURE]
    if meta.get("completion_marker") != MARKER or meta.get("capture_id") != envelope.capture_id:
        failures.append(FailureCode.INCOMPLETE_CAPTURE)
    if meta.get("query_window_start") != envelope.query_window_start or meta.get("query_window_end") != envelope.query_window_end:
        failures.append(FailureCode.INCOMPLETE_CAPTURE)
    try:
        if envelope.query_window_start is None or envelope.query_window_end is None or parse_timestamp(envelope.query_window_start) >= parse_timestamp(envelope.query_window_end):
            failures.append(FailureCode.INCOMPLETE_CAPTURE)
        if parse_timestamp(envelope.query_window_end) > parse_timestamp(envelope.capture_timestamp):
            failures.append(FailureCode.INCOMPLETE_CAPTURE)
    except (ValueError, TypeError):
        failures.append(FailureCode.INCOMPLETE_CAPTURE)
    if meta.get("record_count") != envelope.record_count or meta.get("record_ids") != list(envelope.record_ids):
        failures.append(FailureCode.RECORD_COUNT_MISMATCH)
    if envelope.record_count > policy.max_record_count:
        failures.append(FailureCode.RECORD_COUNT_MISMATCH)
    if type(meta.get("expected_page_count")) is not int or type(meta.get("received_page_count")) is not int:
        failures.append(FailureCode.INCOMPLETE_CAPTURE)
        return failures
    expected = meta["expected_page_count"]
    received = meta["received_page_count"]
    pages = meta.get("pages")
    if expected < 0 or received < 0 or expected > policy.max_page_count or received > policy.max_page_count:
        failures.append(FailureCode.INCOMPLETE_CAPTURE)
    if not isinstance(pages, list):
        failures.append(FailureCode.INCOMPLETE_CAPTURE)
        return failures
    if received != len(pages) or expected != received:
        failures.append(FailureCode.MISSING_PAGE if expected > received else FailureCode.INCOMPLETE_CAPTURE)
    if not pages and envelope.record_count != 0 and expected == 0:
        failures.append(FailureCode.INCOMPLETE_CAPTURE)
    page_ids, seqs, seen_cursors = [], [], set()
    prior_cursor = None
    page_records = []
    for index, page in enumerate(pages):
        if not isinstance(page, dict) or set(page) != PAGE_FIELDS:
            failures.append(FailureCode.INCOMPLETE_CAPTURE)
            continue
        page_id, seq = page.get("page_id"), page.get("sequence")
        if not isinstance(page_id, str) or not page_id or type(seq) is not int or seq < 1:
            failures.append(FailureCode.INVALID_PAGE_SEQUENCE)
            continue
        page_ids.append(page_id); seqs.append(seq)
        cin, cout = page.get("cursor_in"), page.get("cursor_out")
        if index and cin != prior_cursor:
            failures.append(FailureCode.INVALID_CURSOR_CONTINUITY)
        if not isinstance(cout, str) or not cout:
            failures.append(FailureCode.INVALID_CURSOR_CONTINUITY)
        if cout in seen_cursors:
            failures.append(FailureCode.INVALID_CURSOR_CONTINUITY)
        seen_cursors.add(cout); prior_cursor = cout
        if type(page.get("record_count")) is not int or page["record_count"] < 0:
            failures.append(FailureCode.RECORD_COUNT_MISMATCH)
        ids = page.get("record_ids")
        if not isinstance(ids, list) or type(page.get("record_count")) is int and len(ids) != page["record_count"]:
            failures.append(FailureCode.RECORD_COUNT_MISMATCH)
        elif isinstance(ids, list):
            page_records.extend(ids)
        if not isinstance(page.get("content_hash"), str) or len(page["content_hash"]) != 64:
            failures.append(FailureCode.CONTENT_HASH_MISMATCH)
        else:
            material = {k: v for k, v in page.items() if k != "content_hash"}
            digest = hashlib.sha256(canonical_json(material)).hexdigest()
            if digest != page["content_hash"]:
                failures.append(FailureCode.CONTENT_HASH_MISMATCH)
        try:
            if parse_timestamp(page.get("covered_start")) >= parse_timestamp(page.get("covered_end")):
                failures.append(FailureCode.INCOMPLETE_CAPTURE)
        except (ValueError, TypeError):
            failures.append(FailureCode.INCOMPLETE_CAPTURE)
    if len(page_ids) != len(set(page_ids)):
        failures.append(FailureCode.DUPLICATE_PAGE)
    if seqs and seqs != list(range(1, len(seqs) + 1)):
        failures.append(FailureCode.INVALID_PAGE_SEQUENCE)
    if meta.get("page_ids") != page_ids or meta.get("page_sequences") != seqs:
        failures.append(FailureCode.INCOMPLETE_CAPTURE)
    cursors = meta.get("cursors")
    if not isinstance(cursors, list) or len(cursors) != len(pages) + 1:
        failures.append(FailureCode.INVALID_CURSOR_CONTINUITY)
    elif pages:
        if pages[0].get("cursor_in") != cursors[0] or pages[-1].get("cursor_out") != cursors[-1]:
            failures.append(FailureCode.INVALID_CURSOR_CONTINUITY)
        if pagination is not None and (not isinstance(pagination, dict) or pagination.get("first_cursor") != cursors[0] or pagination.get("final_cursor") != cursors[-1]):
            failures.append(FailureCode.INVALID_CURSOR_CONTINUITY)
        for left, right in zip(pages, pages[1:]):
            if left.get("cursor_out") != right.get("cursor_in"):
                failures.append(FailureCode.INVALID_CURSOR_CONTINUITY)
    if len(page_records) != len(set(page_records)):
        failures.append(FailureCode.DUPLICATE_RECORD)
    if len(page_records) != envelope.record_count or page_records != list(envelope.record_ids):
        failures.append(FailureCode.RECORD_COUNT_MISMATCH)
    if pages and all(isinstance(p, dict) and PAGE_FIELDS == set(p) and type(p.get("sequence")) is int for p in pages):
        ordered_pages = sorted(pages, key=lambda p: p["sequence"])
        try:
            if parse_timestamp(ordered_pages[0]["covered_start"]) > parse_timestamp(envelope.query_window_start):
                failures.append(FailureCode.INCOMPLETE_CAPTURE)
            if parse_timestamp(ordered_pages[-1]["covered_end"]) < parse_timestamp(envelope.query_window_end):
                failures.append(FailureCode.INCOMPLETE_CAPTURE)
            for left, right in zip(ordered_pages, ordered_pages[1:]):
                if parse_timestamp(left["covered_end"]) != parse_timestamp(right["covered_start"]):
                    failures.append(FailureCode.INCOMPLETE_CAPTURE)
        except (ValueError, TypeError):
            failures.append(FailureCode.INCOMPLETE_CAPTURE)
    if pagination is None and pages:
        failures.append(FailureCode.INCOMPLETE_CAPTURE)
    if pagination is not None:
        allowed = {"expected_page_count", "received_page_count", "first_cursor", "final_cursor"}
        if not isinstance(pagination, dict) or set(pagination) != allowed:
            failures.append(FailureCode.INCOMPLETE_CAPTURE)
        elif pagination.get("expected_page_count") != expected or pagination.get("received_page_count") != received:
            failures.append(FailureCode.INCOMPLETE_CAPTURE)
    return list(dict.fromkeys(failures))

