from dataclasses import dataclass
from datetime import date, datetime, timezone
from .models import RolloverEvidence, decide, Outcome, EvidenceClass
from .integrity import digest

@dataclass(frozen=True)
class RolloverState:
    account_id:str; server_id:str; broker_date:date; highwater:int; evidence_ids:frozenset

@dataclass(frozen=True)
class SyntheticCalendar:
    allowed_transitions:frozenset

def validate_rollover(state,evidence,calendar,clock,*,caller_proposed_date=None,max_age_seconds=30):
    if not isinstance(evidence,RolloverEvidence): return decide(Outcome.REJECT_INCOMPLETE)
    reasons=[]
    if evidence.payload_hash!=digest(evidence): reasons.append(Outcome.REJECT_AUDIT_FAILURE)
    if evidence.account_id!=state.account_id: reasons.append(Outcome.REJECT_ACCOUNT_MISMATCH)
    if evidence.server_id!=state.server_id: reasons.append(Outcome.REJECT_SERVER_MISMATCH)
    if evidence.prior_date!=state.broker_date or (evidence.prior_date,evidence.proposed_date) not in calendar.allowed_transitions:
        reasons.append(Outcome.REJECT_DATE_ROLLOVER)
    if caller_proposed_date is not None and caller_proposed_date!=evidence.proposed_date: reasons.append(Outcome.REJECT_DATE_ROLLOVER)
    if evidence.sequence<=state.highwater or evidence.evidence_id in state.evidence_ids: reasons.append(Outcome.REJECT_REPLAY)
    if evidence.evidence_class is not EvidenceClass.B_LOCAL: reasons.append(Outcome.REJECT_UNTRUSTED)
    if evidence.broker_timestamp.tzinfo is None or evidence.broker_timestamp.utcoffset() is None or clock.tzinfo is None:
        reasons.append(Outcome.REJECT_INCOMPLETE)
    else:
        age=(clock.astimezone(timezone.utc)-evidence.broker_timestamp.astimezone(timezone.utc)).total_seconds()
        if age<0 or age>max_age_seconds: reasons.append(Outcome.REJECT_STALE)
    return decide(*reasons)
