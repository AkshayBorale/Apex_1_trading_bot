from .decision_engine import decide
from .models import Outcome


def validate_sequence(previous, current, *, stream_key, expected_stream_key, seen_ids=(), evidence_id=None,
                      prior_hash=None, payload_hash=None, contiguous=False):
    reasons = []
    if stream_key != expected_stream_key:
        reasons.append(Outcome.REJECT_ACCOUNT_MISMATCH)
    if current is None:
        reasons.append(Outcome.REJECT_INCOMPLETE)
    elif previous is not None:
        if current == previous:
            reasons.append(Outcome.REJECT_REPLAY)
            if prior_hash and payload_hash and prior_hash != payload_hash:
                reasons.append(Outcome.REJECT_CONFLICT)
        elif current < previous:
            reasons.append(Outcome.REJECT_REPLAY)
        elif contiguous and current != previous + 1:
            reasons.append(Outcome.REJECT_SEQUENCE_GAP)
    if evidence_id and evidence_id in set(seen_ids):
        reasons.append(Outcome.REJECT_REPLAY)
    return decide(reasons)
