"""Content addressing; a digest proves integrity only relative to its input."""
import hashlib
from typing import Mapping
from .canonicalization import canonical_json

HASH_ALGORITHM = "SHA-256"
_CRYPTO_FIELDS = frozenset(("content_hash", "signature_metadata", "hmac_metadata"))


def content_material(envelope_mapping: Mapping[str, object]) -> dict:
    return {key: value for key, value in envelope_mapping.items() if key not in _CRYPTO_FIELDS}


def content_digest(envelope_mapping: Mapping[str, object]) -> str:
    return hashlib.sha256(canonical_json(content_material(envelope_mapping))).hexdigest()


def signed_material(envelope_mapping: Mapping[str, object]) -> bytes:
    """Signature covers the content digest and every non-crypto field."""
    data = dict(content_material(envelope_mapping))
    data["content_hash"] = envelope_mapping.get("content_hash")
    return canonical_json(data)

