# Evidence Envelope and Trust Interfaces — Specification v1.0.0

## Scope and safety

All interfaces are offline and synthetic. This package has no broker/MT5 connectivity and no order or trading interface. A result may only be `ACCEPT_FOR_SYNTHETIC_TEST` or `REJECTED`; it never claims `AUTHENTICATED_BROKER_DATA`. A consuming operation supplies `ExpectedIdentity`, a registered `SurfaceContract`, pinned policy version, prior state, and an injected aware clock. Missing or invalid context fails closed.

## Architecture

`schema.py` parses bounded UTF-8 JSON into a frozen `EvidenceEnvelope`. `canonicalization.py` enforces canonical JSON/timestamp rules; `hashing.py` content-addresses the complete non-cryptographic envelope. Validation then checks schema, identity, completeness, freshness, sequence, provenance and policy. `replay.py` provides SQLite uniqueness/transaction semantics, and requires an independent monotonic anchor to detect DB plus sidecar rollback. `recovery.py` restricts transitions and requires signed recovery proof bound to the database digest, high-water mark and transition ID.

## Trust classes

| Class | Meaning | Implemented boundary | Outcome |
|---|---|---|---|
| A | Broker cryptographic origin | Ed25519 verification mechanics against explicit key registry; no broker root exists | Rejected without valid injected key; synthetic test key never asserts broker origin |
| B | Trusted local process observation | Collector registry match; only synthetic collector origin is accepted | Synthetic-test-only |
| C | Local HMAC integrity | HMAC-SHA256, key ID/status/expiry and constant-time compare; synthetic key origin only | Synthetic-test-only, never broker authentication |
| D | Caller supplied/untrusted | Explicit rejection | Rejected |

No trust promotion occurs. Source labels, hashes, timestamps and HMACs do not prove broker origin.

## Envelope field contract

Wire schema has exactly the fields below; unknown top-level keys are rejected. Canonical JSON encodes the object, while payload and nested metadata are stored as canonical JSON text in the immutable model.

| Field(s) | Type / required status | Rules and trust implications |
|---|---|---|
| `schema_version` | string, required | Must be an explicit policy-accepted version (`1.0`); unsupported versions fail. |
| `evidence_id`, `source_id`, `account_id`, `broker_id`, `server_id`, `capture_id`, `surface_id` | identifier strings, required | ASCII identifier grammar, bounded length; identity fields are compared with consumer context. A name is only a claim. |
| `evidence_class` | enum string, required | Exactly one of A/B/C/D; caller cannot promote it. |
| `evidence_type` | enum-like string, required | Must be one of the seven registered surfaces and match `surface_id`/contract. |
| `collector_id`, `collector_version` | string or null, required keys | Required and validated for B; other classes may be null. B still means local observation only. |
| `symbol_id` | string or null, required key | Required for tick, M1 bar, properties and FX contracts that require a symbol; compared to expected symbol. |
| `capture_timestamp` | canonical UTC string, required | Exact `YYYY-MM-DDTHH:MM:SS.ffffffZ`; timezone-aware consumer time; future skew and age checked. |
| `source_timestamp`, `broker_trade_date` | canonical UTC/date strings or null, required keys | Surface rules determine whether null is allowed; broker date is never inferred from local date and is checked against expected date. |
| `sequence_number`, `high_watermark` | nonnegative bounded integers, required | Integer only, bool excluded; monotonic sequence policy, rollback and gap checks apply. |
| `query_id`, `query_window_start`, `query_window_end` | string/timestamp or null, required keys | Query surfaces bind completeness to requested windows. No default window is synthesized. |
| `pagination_metadata` | object or null, required key | Page counts and start/final cursors must agree with completion record. |
| `completion_metadata` | object, required | Requires explicit completion marker, capture/window binding, page IDs/sequences/cursors, record IDs/count and page hashes. Text references/booleans alone are insufficient. |
| `record_count`, `record_ids` | nonnegative bounded integer and array, required | Count must equal unique IDs and payload records. Duplicates or mismatch fail. |
| `payload` | object, required | Exact surface-specific shape. Financial quantities are decimal strings, never float-coerced. Record array order is significant and preserved. |
| `content_hash`, `hash_algorithm` | lowercase SHA-256 hex and literal `SHA-256`, required | Hash covers every other field except content hash, signature metadata and HMAC metadata. Hash is integrity only, not provenance. |
| `signature_metadata`, `hmac_metadata` | object or null, required keys | Strict algorithm/key/signature shapes; excluded from content hash to avoid circularity. Cryptographic verification binds signature to canonical non-crypto fields plus hash. |
| `parent_evidence_ids` | array of identifiers, required | Unique, stable order is retained; no implicit parent trust inheritance. |
| `validation_context` | exact object `{"purpose":"SYNTHETIC_TEST_ONLY"}` | Marker is not evidence of trust and cannot alter policy or consumer identity. |
| `schema_status` | literal string, required | Must be `UNVALIDATED`; parser does not accept caller assertion of successful validation. |

### Surface payloads

`account_snapshot`: balance, equity, currency. `position_snapshot`: unique positions with record ID, symbol, direction, volume, floating P&L and currency. `deal_history`: unique deals with order/position IDs, symbol, direction, volume, gross, uniquely identified cost components, currency and source time. `market_tick`: bid, ask, last and quote currency. `completed_m1_bar`: OHLC, positive volume, exact one-minute open/close timestamps and literal complete marker. `symbol_properties`: positive contract/tick/volume fields and profit currency. `fx_conversion`: base/quote currencies, positive rate and explicit BID/ASK/MID side. Each payload is exact-key; no unknown nested keys are accepted.

## Canonical serialization and hashing

Input is strict UTF-8; invalid sequences, duplicate object keys, NaN/Infinity, floating point numbers, integers outside signed 64-bit, excessive size/depth/string length, and unsupported timestamp formats fail. Strings are Unicode NFC; object keys sort by Unicode code point; separators are `,` and `:` with no insignificant whitespace; no ASCII escaping; null/booleans use JSON literals. Arrays preserve order. Numeric evidence uses schema-checked decimal strings. Timestamps are UTC with six fractional digits. Canonical bytes are UTF-8. `content_digest` is SHA-256 over the canonical mapping after removing only `content_hash`, `signature_metadata`, and `hmac_metadata`. Signature/HMAC material includes all non-crypto fields and content hash.

## Identity, completeness and freshness

The consumer provides broker, server, account, collector (for B), symbol when required, surface, capture ID and expected broker trade date. Each is checked against the parsed envelope. `completeness.py` checks exact expected/received pages, unique page identifiers and sequence, cursor continuity, requested windows, page hash, capture binding, completion marker and record counts/IDs. Empty results require the same explicit completed-query proof. Freshness is per-surface from pinned policy, with injected UTC clock, maximum future skew, source/capture order, source age and expected broker trade date. Sequence validation is independent and detects non-increasing values, gaps unless explicitly allowed (reference policy disallows), duplicate identity/content, and clock rollback.

## Replay and recovery

SQLite uniqueness constraints are enforced in `BEGIN IMMEDIATE`; accepted consumption stores stream/sequence, evidence/capture IDs, content/payload digests and timestamps. Restart reads the durable store; duplicate and concurrency attempts are rejected transactionally. DB digest must equal sidecar checkpoint and independent anchor. Missing/corrupt/mismatched state raises recovery required. The `MonotonicAnchor` protocol must live outside the database/checkpoint rollback domain; the package ships no production provider. No automatic reset is permitted. Recovery state edges are explicit in `recovery.py`; recovery proof is bound to state digest/high-water/transition and requires configured recovery verification material.

## Policy and failure contract

`PolicyRegistry` pins a named immutable policy; callers cannot weaken thresholds at validation time. Limits include envelope bytes, records, pages, strings, nesting, per-surface age, future skew and cross-surface skew. Unknown policy versions or invalid configuration fail closed. Every failure code prohibits acceptance and blocks downstream risk use. `failures.py` catalogs meaning, detection, severity, recovery and operator-intervention fields. Unexpected `Exception` becomes `INTERNAL_VALIDATION_ERROR` with only a safe exception-class diagnostic; `BaseException` is not swallowed.

## Resource limits and complexity

Reference policy bounds envelope and nested values before model construction. Canonical serialization, schema validation and hash are O(n) in bounded envelope bytes; page/record uniqueness is O(p+r) expected hash-table work; replay lookup uses SQLite unique indexes, with serialized writes. Inputs beyond configured limits reject; they are never truncated or partially accepted.

## Verification references

Test assertions are in `tests/{unit,security,adversarial,property,recovery,integration}`. Exact commands and observed outputs are generated into `reports/TEST_RESULTS.json` and `.md`, security result, protected-file comparison, audit and manifest artifacts. Current test evidence does not establish production behavior; see `SECURITY_LIMITATIONS.md`.
