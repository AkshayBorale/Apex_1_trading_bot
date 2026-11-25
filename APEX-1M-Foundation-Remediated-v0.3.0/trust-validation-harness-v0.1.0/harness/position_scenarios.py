from .decision_engine import decide
from .models import Outcome


def validate_ownership(margin_mode, positions, *, complete, stable_between_snapshots=True):
    reasons = []
    if margin_mode not in {"HEDGING", "NETTING"} or not complete or not stable_between_snapshots:
        reasons.append(Outcome.REJECT_INCOMPLETE)
    if any(getattr(p, "magic_number", None) is None for p in positions):
        reasons.append(Outcome.REJECT_UNTRUSTED)
    if margin_mode == "NETTING" and any(p.magic_number != 2002 for p in positions):
        reasons.append(Outcome.REJECT_UNSAFE_RISK)
    if margin_mode == "HEDGING" and any(p.magic_number != 2002 for p in positions):
        reasons.append(Outcome.REJECT_UNSAFE_RISK)
    return decide(reasons)
