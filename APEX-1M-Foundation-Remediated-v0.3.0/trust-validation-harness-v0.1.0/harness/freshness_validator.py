from datetime import timezone
from .decision_engine import decide
from .models import Outcome


def validate_timestamp(timestamp, clock, policy):
    if timestamp is None:
        return decide((Outcome.REJECT_INCOMPLETE,))
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        return decide((Outcome.REJECT_INCOMPLETE,))
    now = clock.now
    if now.tzinfo is None or now.utcoffset() is None:
        return decide((Outcome.REJECT_INCOMPLETE,))
    age = (now.astimezone(timezone.utc) - timestamp.astimezone(timezone.utc)).total_seconds()
    if age < -policy.max_future_skew_seconds:
        return decide((Outcome.REJECT_STALE,))
    if age > policy.max_age_seconds:
        return decide((Outcome.REJECT_STALE,))
    return decide()


def validate_consistency(timestamps, window_seconds):
    if not timestamps or any(t is None or t.tzinfo is None or t.utcoffset() is None for t in timestamps):
        return decide((Outcome.REJECT_INCOMPLETE,))
    epochs = [t.timestamp() for t in timestamps]
    if max(epochs) - min(epochs) > window_seconds:
        return decide((Outcome.REJECT_STALE,))
    return decide()


def validate_surfaces(surface_timestamps, clock, policies):
    """Require independent freshness policies for each named evidence surface."""
    reasons=[]
    if not surface_timestamps or set(surface_timestamps)!=set(policies):
        return decide((Outcome.REJECT_INCOMPLETE,))
    for surface in sorted(surface_timestamps):
        reasons.extend(validate_timestamp(surface_timestamps[surface],clock,policies[surface]).reasons)
    return decide(reasons)
