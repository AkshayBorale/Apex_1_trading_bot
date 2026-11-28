"""Evidence labels cannot be upgraded by caller assertion."""
from .models import EvidenceClass


def classify(source: str, *, verified_hypothetical_signature: bool = False) -> EvidenceClass:
    if verified_hypothetical_signature:
        # Isolated interface-contract fixture only. Never represents XM/MT5 evidence.
        return EvidenceClass.BROKER_AUTHENTICATED
    mapping = {
        "restricted_local_collector": EvidenceClass.TRUSTED_LOCAL_OBSERVATION,
        "local_hmac": EvidenceClass.LOCAL_HMAC_PROTECTED,
        "caller": EvidenceClass.UNTRUSTED_CALLER_INPUT,
    }
    return mapping.get(source, EvidenceClass.UNTRUSTED_CALLER_INPUT)


def can_satisfy_broker_authenticity(evidence_class: EvidenceClass, *, hypothetical: bool = False) -> bool:
    return hypothetical and evidence_class is EvidenceClass.BROKER_AUTHENTICATED
