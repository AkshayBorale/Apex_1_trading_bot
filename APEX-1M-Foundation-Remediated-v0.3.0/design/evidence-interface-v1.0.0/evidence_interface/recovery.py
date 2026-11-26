"""Fail-closed recovery transition model; no owner recovery root ships in this package."""
import base64
from dataclasses import dataclass
from .canonicalization import canonical_json
from .enums import RecoveryState

_PERMIT_TOKEN = object()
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


@dataclass(frozen=True)
class RecoveryPermit:
    transition_id: str
    database_sha256: str
    high_watermark: int
    issuer_id: str
    trust_origin: str
    _token: object


def verify_recovery_authorization(*, transition_id, database_sha256, high_watermark,
                                  issuer_id, key_id, signature_b64, trusted_keys):
    """Only an explicit externally enrolled recovery key can issue an unlock permit."""
    key = next((k for k in trusted_keys if k.key_id == key_id), None)
    if key is None or key.status != "ACTIVE" or key.algorithm != "Ed25519" or key.trust_origin not in ("OWNER_APPROVED_RECOVERY", "SYNTHETIC_TEST_ONLY"):
        return None
    body = canonical_json({"transition_id": transition_id, "database_sha256": database_sha256,
                           "high_watermark": high_watermark, "issuer_id": issuer_id,
                           "target_state": "RECOVERY_VERIFIED"})
    try:
        signature = base64.b64decode(signature_b64, validate=True)
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        Ed25519PublicKey.from_public_bytes(key.key_bytes).verify(signature, body)
    except Exception:
        return None
    return RecoveryPermit(transition_id, database_sha256, high_watermark, issuer_id,
                          key.trust_origin, _PERMIT_TOKEN)


class RecoveryController:
    def __init__(self, initial=RecoveryState.INITIAL):
        if not isinstance(initial, RecoveryState):
            raise ValueError("known recovery state required")
        self._state = initial

    @property
    def state(self):
        return self._state

    def transition(self, target, *, permit=None):
        if not isinstance(target, RecoveryState) or target not in TRANSITIONS[self._state]:
            return False
        if target == RecoveryState.RECOVERY_VERIFIED:
            if not isinstance(permit, RecoveryPermit) or permit._token is not _PERMIT_TOKEN:
                return False
        if self._state == RecoveryState.RECOVERY_VERIFIED and target == RecoveryState.READY:
            if not isinstance(permit, RecoveryPermit) or permit._token is not _PERMIT_TOKEN:
                return False
        self._state = target
        return True
