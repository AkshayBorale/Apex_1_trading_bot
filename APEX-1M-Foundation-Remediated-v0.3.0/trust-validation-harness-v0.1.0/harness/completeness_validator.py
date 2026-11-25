from .decision_engine import decide
from .models import Outcome


def validate_completeness(*, declared_complete, proof_id, pages_expected=1, pages_received=1,
                          position_ids=(), duplicate_ids=(), missing_ids=(), history_start=None,
                          history_end=None, verified_end=None, contradictory=False):
    reasons = []
    if not declared_complete or not proof_id or pages_received != pages_expected:
        reasons.append(Outcome.REJECT_INCOMPLETE)
    if set(position_ids) != set(duplicate_ids) and duplicate_ids:
        reasons.append(Outcome.REJECT_CONFLICT)
    if duplicate_ids or missing_ids:
        reasons.append(Outcome.REJECT_INCOMPLETE)
    if history_start is not None and history_end is not None and verified_end is not None and verified_end < history_end:
        reasons.append(Outcome.REJECT_INCOMPLETE)
    if contradictory:
        reasons.append(Outcome.REJECT_CONFLICT)
    return decide(reasons)
