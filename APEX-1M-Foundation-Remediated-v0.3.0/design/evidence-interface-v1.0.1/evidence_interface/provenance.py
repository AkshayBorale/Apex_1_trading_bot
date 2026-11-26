"""Separate claimed source, local observation, signer verification and local MAC."""
import base64
import hashlib
import hmac
import json
import re
from .enums import EvidenceClass, FailureCode
from .hashing import signed_material
from .canonicalization import parse_timestamp

_HEX = re.compile(r"^[0-9a-f]{64}$")


def provenance_failures(envelope, policy, trust_material):
    failures = []
    if not isinstance(envelope.source_id, str) or not envelope.source_id.strip():
        failures.append(FailureCode.SOURCE_IDENTITY_MISSING)
    if envelope.evidence_class == EvidenceClass.D_CALLER:
        failures.append(FailureCode.UNTRUSTED_EVIDENCE_CLASS)
    elif envelope.evidence_class == EvidenceClass.A_BROKER_CRYPTOGRAPHIC:
        meta = json.loads(envelope.signature_metadata_json) if envelope.signature_metadata_json is not None else None
        if not isinstance(meta, dict):
            return [FailureCode.SIGNATURE_MISSING]
        if set(meta) != {"algorithm", "key_id", "signature_b64", "issuer_id"} or meta.get("algorithm") != "Ed25519":
            return [FailureCode.UNSUPPORTED_EVIDENCE_CLASS]
        if trust_material is None:
            return [FailureCode.TRUSTED_KEY_MISSING]
        key = next((k for k in trust_material.signature_keys if k.key_id == meta.get("key_id")), None)
        if key is None:
            return [FailureCode.TRUSTED_KEY_MISSING]
        if key.status == "REVOKED":
            return [FailureCode.TRUSTED_KEY_REVOKED]
        if key.status != "ACTIVE" or key.algorithm != "Ed25519" or key.issuer_id != envelope.broker_id or meta.get("issuer_id") != envelope.broker_id:
            return [FailureCode.SIGNATURE_INVALID]
        if key.trust_origin == "SYNTHETIC_TEST_ONLY" and not policy.allow_synthetic_class_a_verification:
            return [FailureCode.UNSUPPORTED_EVIDENCE_CLASS]
        if key.trust_origin not in ("SYNTHETIC_TEST_ONLY", "BROKER_OWNER_APPROVED"):
            return [FailureCode.TRUSTED_KEY_MISSING]
        try:
            signed_at = parse_timestamp(envelope.capture_timestamp)
            if signed_at < parse_timestamp(key.not_before) or signed_at > parse_timestamp(key.not_after):
                return [FailureCode.SIGNATURE_INVALID]
            signature = base64.b64decode(meta.get("signature_b64", ""), validate=True)
            from cryptography.exceptions import InvalidSignature
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
            Ed25519PublicKey.from_public_bytes(key.key_bytes).verify(signature, signed_material(envelope_to_mapping(envelope)))
        except ImportError:
            return [FailureCode.UNSUPPORTED_EVIDENCE_CLASS]
        except (ValueError, TypeError, InvalidSignature):
            return [FailureCode.SIGNATURE_INVALID]
    elif envelope.evidence_class == EvidenceClass.B_TRUSTED_LOCAL:
        if not envelope.collector_id or not envelope.collector_version:
            return [FailureCode.SOURCE_IDENTITY_MISSING]
        if trust_material is None:
            return [FailureCode.UNSUPPORTED_EVIDENCE_CLASS]
        collector = next((c for c in trust_material.collectors if c.collector_id == envelope.collector_id), None)
        if collector is None or collector.status != "ACTIVE" or collector.collector_version != envelope.collector_version:
            return [FailureCode.UNSUPPORTED_EVIDENCE_CLASS]
        if collector.trust_origin != "SYNTHETIC_TEST_ONLY":
            # This package has no OS-authenticated collector IPC or process attestation.
            return [FailureCode.UNSUPPORTED_EVIDENCE_CLASS]
    elif envelope.evidence_class == EvidenceClass.C_LOCAL_HMAC:
        meta = json.loads(envelope.hmac_metadata_json) if envelope.hmac_metadata_json is not None else None
        if not isinstance(meta, dict) or set(meta) != {"algorithm", "key_id", "mac_hex"} or meta.get("algorithm") != "HMAC-SHA256":
            return [FailureCode.HMAC_INVALID]
        if trust_material is None:
            return [FailureCode.TRUSTED_KEY_MISSING]
        key = next((k for k in trust_material.hmac_keys if k.key_id == meta.get("key_id")), None)
        if key is None:
            return [FailureCode.TRUSTED_KEY_MISSING]
        if key.status == "REVOKED":
            return [FailureCode.TRUSTED_KEY_REVOKED]
        if key.status not in ("ACTIVE", "RETIRED") or key.algorithm != "HMAC-SHA256":
            return [FailureCode.HMAC_INVALID]
        if key.trust_origin not in ("SYNTHETIC_TEST_ONLY", "LOCAL_KEYSTORE_APPROVED"):
            return [FailureCode.TRUSTED_KEY_MISSING]
        try:
            captured = parse_timestamp(envelope.capture_timestamp)
            if captured < parse_timestamp(key.not_before) or captured > parse_timestamp(key.not_after):
                return [FailureCode.HMAC_INVALID]
        except (ValueError, TypeError):
            return [FailureCode.HMAC_INVALID]
        supplied = meta.get("mac_hex")
        if not isinstance(supplied, str) or not _HEX.fullmatch(supplied):
            return [FailureCode.HMAC_INVALID]
        actual = hmac.new(key.key_bytes, signed_material(envelope_to_mapping(envelope)), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(supplied, actual):
            return [FailureCode.HMAC_INVALID]
        if key.trust_origin == "LOCAL_KEYSTORE_APPROVED":
            # Key custody/permissions are intentionally not implemented here.
            return [FailureCode.UNSUPPORTED_EVIDENCE_CLASS]
    else:
        failures.append(FailureCode.UNSUPPORTED_EVIDENCE_CLASS)
    return failures


def envelope_to_mapping(envelope):
    from .canonicalization import parse_json
    import json
    payload = parse_json(envelope.payload_json.encode("utf-8"), max_bytes=1_048_576, max_depth=64, max_string_length=1_048_576)
    def thaw(value):
        if hasattr(value, "items"):
            return {k: thaw(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [thaw(v) for v in value]
        return value
    return {
        "schema_version": envelope.schema_version, "evidence_id": envelope.evidence_id,
        "evidence_class": envelope.evidence_class.value, "evidence_type": envelope.evidence_type,
        "source_id": envelope.source_id, "collector_id": envelope.collector_id,
        "collector_version": envelope.collector_version, "account_id": envelope.account_id,
        "broker_id": envelope.broker_id, "server_id": envelope.server_id,
        "symbol_id": envelope.symbol_id, "capture_id": envelope.capture_id,
        "capture_timestamp": envelope.capture_timestamp, "source_timestamp": envelope.source_timestamp,
        "broker_trade_date": envelope.broker_trade_date, "sequence_number": envelope.sequence_number,
        "high_watermark": envelope.high_watermark, "surface_id": envelope.surface_id,
        "query_id": envelope.query_id, "query_window_start": envelope.query_window_start,
        "query_window_end": envelope.query_window_end,
        "pagination_metadata": json.loads(envelope.pagination_metadata_json) if envelope.pagination_metadata_json is not None else None,
        "completion_metadata": json.loads(envelope.completion_metadata_json), "record_count": envelope.record_count,
        "record_ids": list(envelope.record_ids), "payload": payload, "content_hash": envelope.content_hash,
        "hash_algorithm": envelope.hash_algorithm, "signature_metadata": json.loads(envelope.signature_metadata_json) if envelope.signature_metadata_json is not None else None,
        "hmac_metadata": json.loads(envelope.hmac_metadata_json) if envelope.hmac_metadata_json is not None else None,
        "parent_evidence_ids": list(envelope.parent_evidence_ids),
        "validation_context": json.loads(envelope.validation_context_json), "schema_status": envelope.schema_status,
    }
