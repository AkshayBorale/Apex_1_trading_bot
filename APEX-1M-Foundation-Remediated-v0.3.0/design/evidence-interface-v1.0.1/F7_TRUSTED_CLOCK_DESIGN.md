# F-7 Trusted Clock Boundary — Design Gate

**Status:** PARTIAL HOST-ADAPTER IMPLEMENTATION — not integrated into validation, not independently verified, and not a security pass.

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

## 6. Host adapter implementation status

A first host adapter has been added at `evidence_interface/clock.py` as `ChronyNTSClock`. It is a partial implementation, not an end-to-end mitigation.

The selected integration candidate is Chrony with NTS on the recorded Ubuntu 26.04 target. Ubuntu 26.04 release notes state Chrony is the default time daemon for new installations and NTS is enabled by default with Ubuntu time servers. This is a compatibility basis only; the actual VPS configuration has not been inspected or verified.

The adapter:
- calls a fixed `/usr/bin/chronyc` executable with a fixed `127.0.0.1` target;
- reads `tracking`, `sources`, and `authdata`;
- requires one selected, reachable, recent source in an explicit allowlist;
- requires NTS mode and nonzero key/algorithm metadata for that selected source;
- enforces stratum, system offset, root dispersion and Chrony's absolute uncertainty bound;
- compares wall-clock progression to a monotonic counter;
- latches faults until an explicit healthy recovery call; and
- has no public clock/command-runner injection parameters.

The local Chrony command interface must allow read-only monitoring from loopback and expose `authdata` via `opencommands authdata`. The deployment guide is `CHRONY_NTS_DEPLOYMENT_REQUIREMENTS.md`. The host configuration and approved source allowlist are not yet known. No VPS configuration has been changed.

**Critical remaining gap:** `validate_evidence()` and `validate_and_consume_evidence()` still accept caller-supplied `now`. The new adapter is not yet wired into the validator or replay persistence. Therefore F-7 remains **KNOWN LIMITATION / NOT MITIGATED**.

The synthetic replay anchor remains a replay-state test anchor, not a clock trust root. A production-quality mitigation still requires:
- read-only verification and approval of the actual deployment's NTS source allowlist and loopback command access;
- a trusted host bootstrap that owns the adapter and does not accept clock providers from evidence/API callers;
- one immutable sample passed through freshness, sequence, result construction and replay persistence; and
- tests proving every clock failure causes no replay-store, checkpoint or anchor mutation.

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
