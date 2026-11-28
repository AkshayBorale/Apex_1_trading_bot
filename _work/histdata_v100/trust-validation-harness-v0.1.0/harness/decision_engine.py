"""Deterministic rejection aggregation."""
from .models import Decision, Outcome

ORDER = tuple(Outcome)


def decide(reasons=()):
    unique = set(reasons)
    unique.discard(Outcome.ACCEPT_FOR_SYNTHETIC_TEST)
    ordered = tuple(item for item in ORDER if item in unique)
    return Decision(ordered[0] if ordered else Outcome.ACCEPT_FOR_SYNTHETIC_TEST, ordered)


def reject_on_exception(fn, *args, **kwargs):
    """Convert an unexpected validation exception into a conservative rejection."""
    try:
        return fn(*args, **kwargs)
    except Exception:
        return decide((Outcome.REJECT_AUDIT_FAILURE,))
