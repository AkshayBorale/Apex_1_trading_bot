"""Synthetic local HMAC only; no application key or broker signature is used."""
import hashlib
import hmac
import json
from .decision_engine import decide
from .models import EvidenceClass, Outcome


def canonical_bytes(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def local_mac(payload, key):
    if not isinstance(key, bytes) or not key:
        return None
    return hmac.new(key, canonical_bytes(payload), hashlib.sha256).hexdigest()


def verify_local_mac(payload, key, digest):
    expected = local_mac(payload, key)
    return bool(expected and digest and hmac.compare_digest(expected, digest))


def hmac_authenticity_decision(valid_mac):
    # Local integrity never establishes broker origin.
    return decide((Outcome.REJECT_UNTRUSTED,))


def validate_synthetic_key_state(*, key_present=True, key_nonempty=True, symlink=False, permissions_ok=True, owner_ok=True):
    if not key_present or not key_nonempty or symlink or not permissions_ok or not owner_ok:
        return decide((Outcome.REJECT_AUDIT_FAILURE,))
    return decide()

def validate_synthetic_chain(records, key):
    if not records: return decide((Outcome.REJECT_AUDIT_FAILURE,))
    prior=0
    for record in records:
        if record["sequence"] != prior+1: return decide((Outcome.REJECT_AUDIT_FAILURE,))
        if not verify_local_mac(record["payload"],key,record["mac"]): return decide((Outcome.REJECT_AUDIT_FAILURE,))
        prior=record["sequence"]
    return decide()
