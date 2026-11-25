from .decision_engine import decide
from .models import Outcome


def validate_rollover(current_date, proposed_date, *, evidence_valid, account_bound, sequence_valid,
                      timezone_known, contiguous_days=1, restart_locked=False, caller_day_start_changed=False):
    reasons = []
    if restart_locked or caller_day_start_changed or not evidence_valid or not account_bound or not sequence_valid or not timezone_known:
        reasons.append(Outcome.REJECT_DATE_ROLLOVER)
    elif proposed_date < current_date or (proposed_date - current_date).days > contiguous_days:
        reasons.append(Outcome.REJECT_DATE_ROLLOVER)
    return decide(reasons)
