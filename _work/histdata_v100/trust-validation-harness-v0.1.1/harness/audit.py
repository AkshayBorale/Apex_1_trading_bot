import hashlib,hmac,json
from .models import EvidenceClass,Outcome,decide

def local_mac(payload,key):
    if not isinstance(key,bytes) or not key: return None
    raw=json.dumps(payload,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")
    return hmac.new(key,raw,hashlib.sha256).hexdigest()
def verify_local_mac(payload,key,mac):
    expected=local_mac(payload,key)
    return bool(expected and mac and hmac.compare_digest(expected,mac))
def broker_origin_decision(evidence_class,trust_root=None):
    # No project broker trust root exists. Local MAC verification never satisfies this policy.
    if evidence_class is not EvidenceClass.A_HYPOTHETICAL or trust_root is None:
        return decide(Outcome.REJECT_UNTRUSTED)
    return decide(Outcome.REJECT_UNTRUSTED)
def replacement_together_scenario():
    original_key=b"SYNTH_KEY_OLD"; replacement_key=b"SYNTH_KEY_REPLACED"
    old_payload={"account_id":"SYNTH_ACCOUNT_001","equity":"10000.00"}
    forged_payload={"account_id":"SYNTH_ACCOUNT_001","equity":"999999.00"}
    replaced_db_mac=local_mac(forged_payload,replacement_key)
    local_integrity=verify_local_mac(forged_payload,replacement_key,replaced_db_mac)
    origin=broker_origin_decision(EvidenceClass.C_HMAC,trust_root=None)
    return local_integrity,origin
