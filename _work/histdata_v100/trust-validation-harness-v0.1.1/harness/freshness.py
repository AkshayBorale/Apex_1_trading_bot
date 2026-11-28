from .models import AccountSnapshot, Outcome, decide

def validate_freshness(snapshots, now, *, max_age_seconds=60):
    """Validate every supplied account stream independently; one fresh stream cannot mask another."""
    reasons=[]
    if now.tzinfo is None or now.utcoffset() is None: return decide(Outcome.REJECT_INCOMPLETE)
    if not snapshots: return decide(Outcome.REJECT_INCOMPLETE)
    identities=set()
    for item in snapshots:
        if not isinstance(item,AccountSnapshot):
            reasons.append(Outcome.REJECT_INCOMPLETE); continue
        key=item.evidence_id
        if key in identities: reasons.append(Outcome.REJECT_REPLAY)
        identities.add(key)
        if item.timestamp.tzinfo is None or item.timestamp.utcoffset() is None:
            reasons.append(Outcome.REJECT_INCOMPLETE); continue
        age=(now-item.timestamp).total_seconds()
        if age<0 or age>max_age_seconds: reasons.append(Outcome.REJECT_STALE)
    return decide(*reasons)
