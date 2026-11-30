"""Point-of-consumption validator. Success authorizes synthetic tests only."""
import hashlib
from datetime import datetime, timezone

from .clock import ClockFault, trusted_clock_sample
from .completeness import completeness_failures
from .enums import EvidenceClass, FailureCode, Outcome
from .freshness import freshness_failures
from .identity import identity_failures
from .models import ValidationResult
from .policy import InvalidConfiguration, PolicyRegistry
from .provenance import provenance_failures
from .schema import parse_envelope, surface_contract
from .sequence import sequence_failures


_FALLBACK_TIME = "1970-01-01T00:00:00.000000Z"


def _result(evidence_id, evidence_class, policy_version, failures, checks, reference,
            now, diagnostic=None, clock_sample=None):
    unique = tuple(dict.fromkeys(failures))
    accepted = not unique
    try:
        if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("trusted validation time unavailable")
        stamp = now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    except (AttributeError, TypeError, ValueError, OverflowError):
        stamp = _FALLBACK_TIME
        accepted = False
        if not unique:
            unique = (FailureCode.INVALID_CONFIGURATION,)
    return ValidationResult(
        Outcome.ACCEPT_FOR_SYNTHETIC_TEST if accepted else Outcome.REJECTED,
        accepted, evidence_id, evidence_class, policy_version, tuple(checks), unique,
        reference,
        any(x in {
            FailureCode.PERSISTENCE_FAILURE, FailureCode.RECOVERY_REQUIRED,
            FailureCode.SEQUENCE_ROLLBACK, FailureCode.TRUSTED_KEY_REVOKED,
            FailureCode.CLOCK_UNTRUSTED,
        } for x in unique),
        stamp, diagnostic,
        clock_sample.source_id if clock_sample else None,
        clock_sample.sample_id if clock_sample else None,
        clock_sample.uncertainty_ms if clock_sample else None,
    )


def _validate_evidence_at(data, *, expected_identity, policy_registry, policy_version,
                          prior_state, trust_material, broker_date_context, clock_sample):
    """Internal validator using one already-acquired immutable trusted sample."""
    now = clock_sample.wall_utc
    try:
        # Snapshot mutable bytearray inputs once so hashing and parsing consume
        # exactly the same immutable wire representation.
        data = bytes(data) if isinstance(data, (bytes, bytearray)) else data
        raw = data if isinstance(data, bytes) else b"invalid-input"
        reference = hashlib.sha256(raw).hexdigest()[:20]
    except Exception:
        data = b"invalid-input"
        reference = "INVALID-INPUT"
    checks = []
    try:
        if not isinstance(policy_registry, PolicyRegistry):
            raise InvalidConfiguration("trusted policy registry required")
        policy = policy_registry.get(policy_version)
        checks.append("PINNED_POLICY")
        envelope, parse_failures = parse_envelope(data, policy)
        if envelope is None:
            failures = [
                FailureCode[x] if x in FailureCode.__members__ else FailureCode.INVALID_SCHEMA
                for x in parse_failures
            ]
            return _result(None, None, policy_version, failures, checks, reference,
                           now, clock_sample=clock_sample)
        checks.append("STRICT_SCHEMA_AND_CONTENT_HASH")
        contract = surface_contract(envelope.evidence_type)
        failures = []
        failures.extend(identity_failures(envelope, expected_identity, contract))
        checks.append("EXPECTED_IDENTITY")
        failures.extend(completeness_failures(envelope, policy))
        checks.append("SURFACE_COMPLETENESS")
        failures.extend(freshness_failures(
            envelope, expected_identity, policy, now, broker_date_context
        ))
        checks.append("INDEPENDENT_FRESHNESS_AND_BROKER_DATE")
        failures.extend(sequence_failures(envelope, prior_state, policy, now))
        checks.append("STREAM_SEQUENCE_AND_REPLAY_CONTEXT")
        failures.extend(provenance_failures(envelope, policy, trust_material))
        checks.append("PROVENANCE_AND_AUTHENTICATION_CLASS")
        if policy.broker_origin_required and envelope.evidence_class != EvidenceClass.A_BROKER_CRYPTOGRAPHIC:
            failures.append(FailureCode.UNSUPPORTED_EVIDENCE_CLASS)
        checks.append("FAIL_CLOSED_TRUST_POLICY")
        failures = list(dict.fromkeys(failures))
        return _result(envelope.evidence_id, envelope.evidence_class, policy_version,
                       failures, checks, reference, now, clock_sample=clock_sample)
    except InvalidConfiguration as exc:
        return _result(
            None, None, policy_version if isinstance(policy_version, str) else "UNKNOWN",
            [FailureCode.INVALID_CONFIGURATION], checks, reference, now,
            type(exc).__name__, clock_sample,
        )
    except Exception as exc:
        # Safe internal diagnostic stores exception type only; raw exception text is not public output.
        return _result(
            None, None, policy_version if isinstance(policy_version, str) else "UNKNOWN",
            [FailureCode.INTERNAL_VALIDATION_ERROR], checks, reference, now,
            type(exc).__name__, clock_sample,
        )


def validate_evidence(data, *, expected_identity, policy_registry, policy_version,
                      prior_state, trust_material=None, broker_date_context=None):
    """Validate exact wire bytes using the process-installed trusted host clock.

    A caller cannot provide a wall-clock timestamp or clock provider.
    """
    try:
        sample = trusted_clock_sample()
    except ClockFault as exc:
        return _result(
            None, None, policy_version if isinstance(policy_version, str) else "UNKNOWN",
            [FailureCode.CLOCK_UNTRUSTED], (), "TRUSTED-CLOCK-UNAVAILABLE",
            None, type(exc).__name__,
        )
    return _validate_evidence_at(
        data, expected_identity=expected_identity, policy_registry=policy_registry,
        policy_version=policy_version, prior_state=prior_state,
        trust_material=trust_material, broker_date_context=broker_date_context,
        clock_sample=sample,
    )


def validate_bundle(envelopes, *, policy_registry, policy_version):
    """Coherence is checked separately; each evidence still needs point-use validation."""
    from .freshness import bundle_failures
    try:
        return tuple(bundle_failures(envelopes, policy_registry.get(policy_version)))
    except Exception:
        return (FailureCode.INTERNAL_VALIDATION_ERROR,)


def validate_and_consume_evidence(data, *, expected_identity, policy_registry, policy_version,
                                  replay_store, trust_material=None, broker_date_context=None):
    """Validate and persist under one immutable sample from the installed host clock."""
    from dataclasses import replace
    from .replay import RecoveryRequired
    try:
        sample = trusted_clock_sample()
    except ClockFault as exc:
        # Clock failure is checked before reading or mutating replay state.
        return _result(
            None, None, policy_version if isinstance(policy_version, str) else "UNKNOWN",
            [FailureCode.CLOCK_UNTRUSTED], (), "TRUSTED-CLOCK-UNAVAILABLE",
            None, type(exc).__name__,
        )
    now = sample.wall_utc
    try:
        policy = policy_registry.get(policy_version)
        if replay_store.recovery_state().value != "READY":
            return _result(None, None, policy_version, [FailureCode.RECOVERY_REQUIRED],
                           (), "RECOVERY-STATE-NOT-READY", now, clock_sample=sample)
        envelope, parse_failures = parse_envelope(data, policy)
        if envelope is None:
            return _result(
                None, None, policy_version,
                [FailureCode[x] if x in FailureCode.__members__ else FailureCode.INVALID_SCHEMA
                 for x in parse_failures],
                (), "INVALID-ENVELOPE", now, clock_sample=sample,
            )
        prior = replay_store.prior_state_for(envelope)
        result = _validate_evidence_at(
            data, expected_identity=expected_identity, policy_registry=policy_registry,
            policy_version=policy_version, prior_state=prior, trust_material=trust_material,
            broker_date_context=broker_date_context, clock_sample=sample,
        )
        if not result.accepted:
            return result
        consumed = replay_store._persist_validated(
            envelope,
            validated_at=now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            clock_sample=sample,
        )
        if not consumed.accepted:
            return replace(
                result, outcome=Outcome.REJECTED, accepted=False,
                failed_checks=tuple(dict.fromkeys(result.failed_checks + (consumed.failure,))),
                recovery_required=consumed.failure in (
                    FailureCode.RECOVERY_REQUIRED, FailureCode.PERSISTENCE_FAILURE
                ),
            )
        return result
    except RecoveryRequired:
        return _result(None, None, policy_version, [FailureCode.RECOVERY_REQUIRED],
                       (), "REPLAY-STATE-UNAVAILABLE", now, clock_sample=sample)
    except Exception as exc:
        return _result(
            None, None, policy_version, [FailureCode.INTERNAL_VALIDATION_ERROR],
            (), "VALIDATION-PIPELINE-ERROR", now, type(exc).__name__, sample,
        )
