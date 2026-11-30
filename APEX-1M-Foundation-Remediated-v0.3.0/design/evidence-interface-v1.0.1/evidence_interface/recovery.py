"""Ed25519-signed, scoped, time-bounded synthetic recovery authorization."""
import base64
import re
from dataclasses import dataclass
from datetime import datetime, timezone

from .canonicalization import CanonicalizationError, canonical_json, parse_timestamp
from .clock import ClockFault, trusted_clock_sample
from .enums import FailureCode, RecoveryState

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_PERMIT_FIELDS = frozenset(("permit_id", "permit_version", "issuer_id", "key_id", "target_state", "scope",
    "recovery_session_id", "evidence_reference", "issued_at", "not_before", "expires_at", "nonce",
    "signature_algorithm", "database_sha256", "high_watermark"))


@dataclass(frozen=True)
class RecoveryPermit:
    permit_id: str
    permit_version: str
    issuer_id: str
    key_id: str
    target_state: str
    scope: str
    recovery_session_id: str
    evidence_reference: str
    issued_at: str
    not_before: str
    expires_at: str
    nonce: str
    signature_algorithm: str
    signature: str
    database_sha256: str
    high_watermark: int

    def signed_mapping(self):
        return {name: getattr(self, name) for name in sorted(_PERMIT_FIELDS)}


@dataclass(frozen=True)
class TrustedRecoveryKey:
    issuer_id: str
    key_id: str
    public_key: bytes
    algorithm: str
    valid_from: str
    valid_until: str
    revoked_at: str = None
    allowed_purposes: tuple = ("RECOVERY",)
    key_status: str = "ACTIVE"


@dataclass(frozen=True)
class RecoveryTrustConfiguration:
    keys: tuple

    def __post_init__(self):
        if not isinstance(self.keys, tuple) or any(not isinstance(k, TrustedRecoveryKey) for k in self.keys):
            raise ValueError("immutable recovery key tuple required")
        ids = [k.key_id for k in self.keys]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate or ambiguous recovery key id")

    def resolve(self, issuer_id, key_id):
        matches = [key for key in self.keys if key.issuer_id == issuer_id and key.key_id == key_id]
        return matches[0] if len(matches) == 1 else None


@dataclass(frozen=True)
class RecoveryAuthorizationContext:
    issuer_id: str
    key_id: str
    scope: str
    recovery_session_id: str
    evidence_reference: str
    trust_configuration: RecoveryTrustConfiguration


TRANSITIONS = {
    RecoveryState.INITIAL: {RecoveryState.EVIDENCE_PENDING, RecoveryState.RECOVERY_REQUIRED, RecoveryState.LOCKED},
    RecoveryState.READY: {RecoveryState.EVIDENCE_PENDING, RecoveryState.RECOVERY_REQUIRED, RecoveryState.LOCKED},
    RecoveryState.EVIDENCE_PENDING: {RecoveryState.VALIDATED, RecoveryState.REJECTED, RecoveryState.RECOVERY_REQUIRED, RecoveryState.LOCKED},
    RecoveryState.VALIDATED: {RecoveryState.EVIDENCE_PENDING, RecoveryState.RECOVERY_REQUIRED, RecoveryState.LOCKED},
    RecoveryState.REJECTED: {RecoveryState.EVIDENCE_PENDING, RecoveryState.RECOVERY_REQUIRED, RecoveryState.LOCKED},
    RecoveryState.RECOVERY_REQUIRED: {RecoveryState.RECOVERY_IN_PROGRESS, RecoveryState.LOCKED},
    RecoveryState.RECOVERY_IN_PROGRESS: {RecoveryState.RECOVERY_VERIFIED, RecoveryState.RECOVERY_REQUIRED, RecoveryState.LOCKED},
    RecoveryState.RECOVERY_VERIFIED: {RecoveryState.READY, RecoveryState.LOCKED},
    RecoveryState.LOCKED: {RecoveryState.RECOVERY_IN_PROGRESS},
}


def canonical_permit_bytes(permit):
    """Canonical bytes authenticated by the recovery signing key; signature excluded."""
    if not isinstance(permit, RecoveryPermit):
        raise ValueError("typed recovery permit required")
    mapping = permit.signed_mapping()
    if set(mapping) != _PERMIT_FIELDS:
        raise ValueError("permit schema mismatch")
    return canonical_json(mapping)


def _recovery_authorization_failure_at(permit, *, expected_issuer, expected_key_id, expected_scope,
                                        recovery_session_id, evidence_reference, target_state,
                                        trust_configuration, now, nonce_used=False,
                                        expected_database_sha256=None, expected_high_watermark=None):
    """Internal verifier using a previously acquired trusted clock instant."""
    if not isinstance(permit, RecoveryPermit) or not isinstance(trust_configuration, RecoveryTrustConfiguration):
        return FailureCode.RECOVERY_SIGNATURE_MISSING
    try:
        if not all(isinstance(x, str) and _ID.fullmatch(x) for x in (
            permit.permit_id, permit.issuer_id, permit.key_id, permit.target_state, permit.scope,
            permit.recovery_session_id, permit.evidence_reference, permit.nonce,
            expected_issuer, expected_key_id, expected_scope, recovery_session_id, evidence_reference)):
            return FailureCode.RECOVERY_SCOPE_MISMATCH
        if permit.permit_version != "1" or permit.signature_algorithm != "Ed25519":
            return FailureCode.RECOVERY_SIGNATURE_INVALID
        if permit.issuer_id != expected_issuer:
            return FailureCode.RECOVERY_ISSUER_MISMATCH
        if expected_issuer not in {key.issuer_id for key in trust_configuration.keys}:
            return FailureCode.RECOVERY_ISSUER_MISMATCH
        if permit.key_id != expected_key_id:
            return FailureCode.RECOVERY_KEY_UNKNOWN
        if permit.scope != expected_scope or permit.target_state != target_state.value:
            return FailureCode.RECOVERY_SCOPE_MISMATCH
        if permit.recovery_session_id != recovery_session_id:
            return FailureCode.RECOVERY_SESSION_MISMATCH
        if permit.evidence_reference != evidence_reference:
            return FailureCode.RECOVERY_SCOPE_MISMATCH
        if not _HEX64.fullmatch(permit.database_sha256) or type(permit.high_watermark) is not int or permit.high_watermark < 0:
            return FailureCode.RECOVERY_SIGNATURE_INVALID
        if expected_database_sha256 is not None and permit.database_sha256 != expected_database_sha256:
            return FailureCode.RECOVERY_SCOPE_MISMATCH
        if expected_high_watermark is not None and permit.high_watermark != expected_high_watermark:
            return FailureCode.RECOVERY_SCOPE_MISMATCH
        issued = parse_timestamp(permit.issued_at)
        not_before = parse_timestamp(permit.not_before)
        expires = parse_timestamp(permit.expires_at)
        if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
            return FailureCode.INVALID_CONFIGURATION
        now = now.astimezone(timezone.utc)
        if not_before < issued or expires <= not_before or issued > now:
            return FailureCode.RECOVERY_SIGNATURE_INVALID
        if now < not_before:
            return FailureCode.RECOVERY_PERMIT_NOT_YET_VALID
        if now >= expires:
            return FailureCode.RECOVERY_PERMIT_EXPIRED
        if nonce_used:
            return FailureCode.RECOVERY_NONCE_REPLAY
        key = trust_configuration.resolve(expected_issuer, expected_key_id)
        if key is None:
            return FailureCode.RECOVERY_KEY_UNKNOWN
        if key.key_status == "REVOKED" or key.revoked_at is not None:
            return FailureCode.RECOVERY_KEY_REVOKED
        if key.key_status != "ACTIVE":
            return FailureCode.RECOVERY_KEY_DISABLED
        if key.algorithm != "Ed25519" or "RECOVERY" not in key.allowed_purposes:
            return FailureCode.RECOVERY_KEY_PURPOSE_INVALID
        key_from = parse_timestamp(key.valid_from)
        key_until = parse_timestamp(key.valid_until)
        if now < key_from:
            return FailureCode.RECOVERY_KEY_NOT_YET_VALID
        if now >= key_until:
            return FailureCode.RECOVERY_KEY_EXPIRED
        if issued < key_from:
            return FailureCode.RECOVERY_KEY_NOT_YET_VALID
        if issued >= key_until:
            return FailureCode.RECOVERY_KEY_EXPIRED
        if key.revoked_at is not None and now >= parse_timestamp(key.revoked_at):
            return FailureCode.RECOVERY_KEY_REVOKED
        if not permit.signature:
            return FailureCode.RECOVERY_SIGNATURE_MISSING
        signature = base64.b64decode(permit.signature, validate=True)
        if len(signature) != 64 or len(key.public_key) != 32:
            return FailureCode.RECOVERY_SIGNATURE_INVALID
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        Ed25519PublicKey.from_public_bytes(key.public_key).verify(signature, canonical_permit_bytes(permit))
        return None
    except ImportError:
        return FailureCode.RECOVERY_CRYPTO_UNAVAILABLE
    except (CanonicalizationError, TypeError, ValueError, OverflowError):
        return FailureCode.RECOVERY_SIGNATURE_INVALID
    except Exception:
        return FailureCode.RECOVERY_SIGNATURE_INVALID


def recovery_authorization_failure(permit, *, expected_issuer, expected_key_id, expected_scope,
                                   recovery_session_id, evidence_reference, target_state,
                                   trust_configuration, nonce_used=False,
                                   expected_database_sha256=None, expected_high_watermark=None):
    """Verify a recovery permit using the process-installed trusted host clock."""
    try:
        now = trusted_clock_sample().wall_utc
    except ClockFault:
        return FailureCode.CLOCK_UNTRUSTED
    return _recovery_authorization_failure_at(
        permit, expected_issuer=expected_issuer, expected_key_id=expected_key_id,
        expected_scope=expected_scope, recovery_session_id=recovery_session_id,
        evidence_reference=evidence_reference, target_state=target_state,
        trust_configuration=trust_configuration, now=now, nonce_used=nonce_used,
        expected_database_sha256=expected_database_sha256,
        expected_high_watermark=expected_high_watermark,
    )


class RecoveryController:
    def __init__(self, initial=RecoveryState.INITIAL):
        if not isinstance(initial, RecoveryState):
            raise ValueError("known recovery state required")
        self._state = initial

    @property
    def state(self):
        return self._state

    def transition(self, target, *, permit=None, authorization=None, nonce_used=False,
                   expected_database_sha256=None, expected_high_watermark=None):
        if not isinstance(target, RecoveryState) or target not in TRANSITIONS[self._state]:
            return FailureCode.RECOVERY_REQUIRED
        if target in (RecoveryState.RECOVERY_VERIFIED, RecoveryState.READY):
            if not isinstance(authorization, RecoveryAuthorizationContext):
                return FailureCode.RECOVERY_SIGNATURE_MISSING
            failure = recovery_authorization_failure(permit,
                expected_issuer=authorization.issuer_id, expected_key_id=authorization.key_id,
                expected_scope=authorization.scope, recovery_session_id=authorization.recovery_session_id,
                evidence_reference=authorization.evidence_reference, target_state=target,
                trust_configuration=authorization.trust_configuration,
                nonce_used=nonce_used, expected_database_sha256=expected_database_sha256,
                expected_high_watermark=expected_high_watermark)
            if failure is not None:
                return failure
        self._state = target
        return None
