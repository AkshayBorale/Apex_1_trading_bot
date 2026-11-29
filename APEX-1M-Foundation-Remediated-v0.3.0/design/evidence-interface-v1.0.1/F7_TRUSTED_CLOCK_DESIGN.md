# F-7 Trusted Clock Boundary — Design Gate

**Status:** DESIGN ONLY — not implemented, not independently verified, and not a security pass.

## 1. Confirmed defect

The current v1.0.1 public functions accept caller-provided `now`:

- `validate_evidence(..., now=...)`
- `validate_and_consume_evidence(..., now=...)`

That value is used by freshness validation, sequence validation, and replay persistence as `validated_at`. A caller can submit a far-future time with matching evidence timestamps, advance the stream's persisted validation watermark, and cause subsequent legitimate records to fail with `SEQUENCE_ROLLBACK`.

The existing adversarial test reproduces this behavior. It does not mitigate it.

## 2. Security requirement

The consuming API must not accept a timestamp value supplied by the evidence payload or by an untrusted caller. It must obtain one coherent time sample from a trusted host adapter and use that exact sample for:

1. freshness and future-skew validation;
2. prior-validation-time monotonicity checks;
3. persisted `validation_timestamp`;
4. diagnostics/evidence records that describe the validation instant.

The same immutable sample must flow through the complete validate-and-consume transaction. A second clock read during that transaction could create inconsistent decisions.

## 3. Required adapter contract

The production adapter should provide an immutable sample with at least:

- `wall_utc`: timezone-aware UTC wall-clock instant;
- `monotonic_ns`: monotonic counter sampled as close as possible to `wall_utc`;
- `source_id`: configured trusted time-source identity;
- `synchronized`: explicit health/synchronization state;
- `uncertainty_ms`: current upper bound on time uncertainty;
- `sample_id` or generation: unique sample identity for audit correlation.

The evidence-interface package must validate the sample's structure and policy bounds. The adapter—not evidence data or a request parameter—must own source selection and sampling.

**Important:** renaming the public `now` argument to `clock` or accepting an arbitrary clock callback does not solve F-7. A caller-controlled provider is still caller-controlled. The trust boundary must be established by the host adapter and deployment configuration.

## 4. Fail-closed rules

Reject validation before persistence when any of the following is true:

- no trusted adapter is configured;
- the adapter reports unsynchronized or unhealthy time;
- wall time is not timezone-aware UTC;
- the sample has invalid or negative monotonic data;
- uncertainty exceeds the configured maximum;
- wall-clock progression and monotonic progression disagree beyond the configured discontinuity tolerance;
- wall time is implausibly far in the future or past relative to the adapter's independently established trusted-time bound;
- the sample is not strictly later than the prior persisted validation time;
- the source identity or sample generation changes unexpectedly during one transaction.

A clock fault must not advance the replay ledger, checkpoint, anchor, or validation-time watermark. Do not silently fall back to `datetime.now()`, payload timestamps, caller timestamps, or a cached future value.

## 5. Monotonicity and restart semantics

Within one process lifetime, compare successive wall-clock deltas with monotonic-counter deltas and enforce a configured tolerance. Persist the last accepted wall-clock instant and trusted source identity.

A monotonic counter generally cannot be compared across host reboot/process restart. After restart, the adapter must re-establish synchronized trusted wall time before validation resumes. If that cannot be proven, the system remains fail-closed; do not automatically reset the persisted watermark.

Recovery from a clock fault must be an explicit, auditable operation after the adapter reports healthy time. It must not erase replay state or lower a watermark.

## 6. Current implementation limitation

This repository contains no production trusted-time provider, no authenticated time-source configuration, and no production host adapter. The existing synthetic anchor is a replay-state test anchor, not a clock trust root. Therefore this repository alone cannot honestly claim an independently trusted clock.

A production-quality F-7 mitigation requires both:
- an adapter implementation bound to a deployment-approved trusted time source; and
- interface tests proving the adapter cannot be overridden by untrusted evidence/request inputs.

Until those dependencies exist, the correct status remains **KNOWN LIMITATION / NOT MITIGATED**.

## 7. Required test matrix

| Scenario | Expected result | Persistence effect |
|---|---|---|
| Future evidence timestamp beyond policy skew | Reject | No writes |
| Caller attempts to supply a future validation time | No public input path; ignored/rejected at adapter boundary | No writes |
| Trusted source reports unsynchronized | Reject | No writes |
| Trusted source uncertainty exceeds maximum | Reject | No writes |
| Wall clock jumps forward while monotonic barely advances | Reject discontinuity | No writes |
| Wall clock jumps backward while monotonic advances | Reject discontinuity | No writes |
| Validation sample is not later than persisted watermark | Reject rollback | No writes |
| Trusted source identity unexpectedly changes | Reject pending re-establishment | No writes |
| Process restart with healthy trusted source and later wall time | Resume under policy | Exactly one valid sequence commit |
| Process restart without trusted time health | Remain blocked | No writes |
| Clock recovers after fault | Resume only after explicit healthy re-sample; no watermark reset | No writes during fault; normal writes after recovery |

Tests must assert not only the returned failure code but also unchanged record count, sequence high-watermark, checkpoint digest, and external anchor generation/digest.

## 8. Implementation order

1. Identify and approve the actual deployment trusted-time source and its health API.
2. Implement the host adapter outside the evidence payload/request surface.
3. Replace public `now` arguments with a single internal clock-sample flow.
4. Thread the immutable sample through freshness, sequence, result construction, and persistence.
5. Add the test matrix above, including clock-fault recovery and restart cases.
6. Run full offline suites, static audits, mutation probes, and exact-HEAD CI.
7. Obtain independent review before changing F-7 status.

## 9. Safety boundary

This document does not authorize broker connectivity, MT5/XM integration, order submission, live execution, G1 acceptance, or Phase 2.3. The interface remains synthetic/offline-only and SHADOW_SIM-only.
