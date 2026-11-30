"""Stable failure catalog: every negative result blocks downstream decisions."""
from .enums import FailureCode
from .models import FailureDefinition

_HIGH = {
    FailureCode.ACCOUNT_MISMATCH, FailureCode.BROKER_MISMATCH, FailureCode.SERVER_MISMATCH,
    FailureCode.SYMBOL_MISMATCH, FailureCode.SURFACE_MISMATCH, FailureCode.CAPTURE_MISMATCH,
    FailureCode.UNTRUSTED_EVIDENCE_CLASS, FailureCode.UNSUPPORTED_EVIDENCE_CLASS,
    FailureCode.SIGNATURE_MISSING, FailureCode.SIGNATURE_INVALID, FailureCode.TRUSTED_KEY_MISSING,
    FailureCode.TRUSTED_KEY_REVOKED, FailureCode.HMAC_INVALID, FailureCode.CONTENT_HASH_MISMATCH,
    FailureCode.INCOMPLETE_CAPTURE, FailureCode.MISSING_PAGE, FailureCode.DUPLICATE_PAGE,
    FailureCode.INVALID_PAGE_SEQUENCE, FailureCode.INVALID_CURSOR_CONTINUITY,
    FailureCode.DUPLICATE_RECORD, FailureCode.RECORD_COUNT_MISMATCH, FailureCode.SEQUENCE_ROLLBACK,
    FailureCode.SEQUENCE_GAP, FailureCode.REPLAY_DETECTED, FailureCode.DUPLICATE_EVIDENCE_ID,
    FailureCode.DUPLICATE_CAPTURE_ID, FailureCode.PERSISTENCE_FAILURE, FailureCode.RECOVERY_REQUIRED,
    FailureCode.CROSS_SURFACE_INCONSISTENCY, FailureCode.RECOVERY_SIGNATURE_MISSING,
    FailureCode.RECOVERY_SIGNATURE_INVALID, FailureCode.RECOVERY_ISSUER_MISMATCH,
    FailureCode.RECOVERY_KEY_UNKNOWN, FailureCode.RECOVERY_KEY_REVOKED,
    FailureCode.RECOVERY_KEY_DISABLED, FailureCode.RECOVERY_KEY_NOT_YET_VALID,
    FailureCode.RECOVERY_KEY_EXPIRED, FailureCode.RECOVERY_KEY_PURPOSE_INVALID,
    FailureCode.RECOVERY_PERMIT_EXPIRED, FailureCode.RECOVERY_PERMIT_NOT_YET_VALID,
    FailureCode.RECOVERY_NONCE_REPLAY, FailureCode.RECOVERY_SCOPE_MISMATCH,
    FailureCode.RECOVERY_SESSION_MISMATCH, FailureCode.RECOVERY_CRYPTO_UNAVAILABLE,
    FailureCode.INVALID_POSITION_VOLUME, FailureCode.INVALID_DEAL_VOLUME,
    FailureCode.INVALID_BROKER_DATE, FailureCode.BROKER_DATE_MISMATCH,
    FailureCode.HISTORICAL_CONTEXT_REQUIRED, FailureCode.HISTORICAL_WINDOW_VIOLATION,
    FailureCode.HISTORICAL_EVIDENCE_NOT_ALLOWED_FOR_CURRENT_RISK, FailureCode.INVALID_SEQUENCE,
    FailureCode.PROTECTED_REPORT_MODIFIED, FailureCode.CLOCK_UNTRUSTED,
}
_CRITICAL = {FailureCode.INTERNAL_VALIDATION_ERROR}


def definitions():
    result = {}
    for code in FailureCode:
        severity = "CRITICAL" if code in _CRITICAL else ("HIGH" if code in _HIGH else "MEDIUM")
        result[code.value] = FailureDefinition(code, code.value.replace("_", " ").lower(),
            "Detected by strict schema, provenance, identity, freshness, completeness, replay, or state validation.",
            severity, True, True,
            code in {FailureCode.PERSISTENCE_FAILURE, FailureCode.RECOVERY_REQUIRED, FailureCode.SEQUENCE_ROLLBACK, FailureCode.CLOCK_UNTRUSTED},
            code in {FailureCode.PERSISTENCE_FAILURE, FailureCode.RECOVERY_REQUIRED, FailureCode.TRUSTED_KEY_REVOKED, FailureCode.CLOCK_UNTRUSTED})
    return result

FAILURE_CATALOG = definitions()
