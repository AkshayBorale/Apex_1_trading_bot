from .decision_engine import decide
from .models import EvidenceClass, Outcome


def validate_evidence_class(evidence_class, *, signature_valid=False, trust_root_known=False,
                            signature_present=False, key_expired=False, required_class=EvidenceClass.BROKER_AUTHENTICATED):
    if required_class is EvidenceClass.BROKER_AUTHENTICATED:
        if evidence_class is not EvidenceClass.BROKER_AUTHENTICATED or not trust_root_known:
            return decide((Outcome.REJECT_UNTRUSTED,))
        if not signature_present or key_expired or not signature_valid:
            return decide((Outcome.REJECT_INVALID_SIGNATURE,))
    elif evidence_class is EvidenceClass.UNTRUSTED_CALLER_INPUT:
        return decide((Outcome.REJECT_UNTRUSTED,))
    return decide()
