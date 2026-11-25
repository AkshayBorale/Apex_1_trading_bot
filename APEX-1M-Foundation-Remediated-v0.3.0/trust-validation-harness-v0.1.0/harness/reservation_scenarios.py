from .decision_engine import decide
from .models import Outcome


def reconcile_reservation(*, status, reference, matching_order=False, matching_deal=False,
                          complete=False, account_bound=False, within_window=False, evidence_id=None,
                          used_evidence=(), audit_atomic=True, already_released=False):
    reasons = []
    if status not in {"submitted", "open"} or already_released:
        reasons.append(Outcome.REJECT_CONFLICT)
    if not matching_order and not matching_deal:
        reasons.append(Outcome.REJECT_INCOMPLETE)
    if not complete or not account_bound or not within_window:
        reasons.append(Outcome.REJECT_INCOMPLETE)
    if not evidence_id or evidence_id in set(used_evidence):
        reasons.append(Outcome.REJECT_REPLAY if evidence_id else Outcome.REJECT_INCOMPLETE)
    if not audit_atomic:
        reasons.append(Outcome.REJECT_AUDIT_FAILURE)
    # Reference text is intentionally ignored: it is a label, never proof.
    return decide(reasons)
