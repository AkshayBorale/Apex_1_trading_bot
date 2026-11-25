"""Typed immutable fictional evidence records for the v0.1.1 design tests."""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Optional, Tuple

class EvidenceClass(str, Enum):
    A_HYPOTHETICAL = "A_BROKER_AUTHENTICATED_HYPOTHETICAL_ONLY"
    B_LOCAL = "B_TRUSTED_LOCAL_OBSERVATION"
    C_HMAC = "C_LOCAL_HMAC_PROTECTED"
    D_CALLER = "D_UNTRUSTED_CALLER_INPUT"

class CostInclusion(str,Enum):
    EXPLICIT="EXPLICIT"
    ALREADY_IN_EXECUTION_PRICE="ALREADY_IN_EXECUTION_PRICE"

class Outcome(str, Enum):
    ACCEPT_FOR_SYNTHETIC_TEST="ACCEPT_FOR_SYNTHETIC_TEST"
    REJECT_UNTRUSTED="REJECT_UNTRUSTED"
    REJECT_STALE="REJECT_STALE"
    REJECT_INCOMPLETE="REJECT_INCOMPLETE"
    REJECT_ACCOUNT_MISMATCH="REJECT_ACCOUNT_MISMATCH"
    REJECT_SERVER_MISMATCH="REJECT_SERVER_MISMATCH"
    REJECT_REPLAY="REJECT_REPLAY"
    REJECT_SEQUENCE_GAP="REJECT_SEQUENCE_GAP"
    REJECT_CONFLICT="REJECT_CONFLICT"
    REJECT_DATE_ROLLOVER="REJECT_DATE_ROLLOVER"
    REJECT_UNSAFE_RISK="REJECT_UNSAFE_RISK"
    REJECT_UNSUPPORTED_CURRENCY="REJECT_UNSUPPORTED_CURRENCY"
    REJECT_COST_MISMATCH="REJECT_COST_MISMATCH"
    REJECT_AUDIT_FAILURE="REJECT_AUDIT_FAILURE"

ORDER=tuple(Outcome)
@dataclass(frozen=True)
class Decision:
    outcome: Outcome
    reasons: Tuple[Outcome,...]
    accepted: bool

def decide(*reasons):
    ordered=tuple(r for r in ORDER if r in set(reasons) and r is not Outcome.ACCEPT_FOR_SYNTHETIC_TEST)
    return Decision(ordered[0] if ordered else Outcome.ACCEPT_FOR_SYNTHETIC_TEST, ordered, not ordered)

def _aware(value, name):
    if value is not None and (value.tzinfo is None or value.utcoffset() is None):
        raise ValueError(f"{name} must be timezone-aware")

def _decimal(value, name):
    if not isinstance(value,Decimal) or not value.is_finite(): raise ValueError(f"{name} must be finite Decimal")

@dataclass(frozen=True)
class AccountSnapshot:
    evidence_id:str; account_id:str; server_id:str; currency:str
    balance:Decimal; equity:Decimal; floating_pnl:Decimal
    timestamp:datetime; broker_date:date; sequence:int; payload_hash:str
    evidence_class:EvidenceClass
    def __post_init__(self):
        if not all((self.evidence_id,self.account_id,self.server_id,self.currency,self.payload_hash)): raise ValueError("account identity fields required")
        for n in ("balance","equity","floating_pnl"): _decimal(getattr(self,n),n)
        _aware(self.timestamp,"timestamp")
        if self.sequence<1: raise ValueError("sequence must be positive")

@dataclass(frozen=True)
class PnlComponent:
    component_id:str; category:str; amount:Decimal; currency:str; source_reference:str
    attribution_reference:str; inclusion_status:CostInclusion=CostInclusion.EXPLICIT
    def __post_init__(self):
        if not all((self.component_id,self.category,self.currency,self.source_reference,self.attribution_reference)): raise ValueError("cost provenance fields required")
        _decimal(self.amount,"amount")

@dataclass(frozen=True)
class PositionEvidence:
    position_id:str; account_id:str; server_id:str; symbol:str; direction:str
    volume:Decimal; magic:Optional[int]; gross_floating:Decimal
    costs:Tuple[PnlComponent,...]; timestamp:datetime; sequence:int; payload_hash:str
    evidence_class:EvidenceClass=EvidenceClass.B_LOCAL
    intent_id:Optional[str]=None; reservation_id:Optional[str]=None
    def __post_init__(self):
        if not all((self.position_id,self.account_id,self.server_id,self.symbol,self.direction,self.payload_hash)): raise ValueError("position identity fields required")
        for n in ("volume","gross_floating"): _decimal(getattr(self,n),n)
        if self.volume<=0 or self.direction not in {"BUY","SELL"}: raise ValueError("invalid position volume or direction")
        _aware(self.timestamp,"position timestamp")

@dataclass(frozen=True)
class DealEvidence:
    deal_id:str; order_id:str; position_id:Optional[str]; intent_id:str; reservation_id:str
    account_id:str; server_id:str; symbol:str; direction:str; volume:Decimal
    timestamp:datetime; sequence:int; payload_hash:str
    evidence_class:EvidenceClass=EvidenceClass.B_LOCAL
    def __post_init__(self):
        if not all((self.deal_id,self.order_id,self.intent_id,self.reservation_id,self.account_id,self.server_id,self.symbol,self.payload_hash)): raise ValueError("deal identity fields required")
        _decimal(self.volume,"volume"); _aware(self.timestamp,"deal timestamp")

@dataclass(frozen=True)
class OrderEvidence:
    order_id:str; intent_id:str; reservation_id:str; account_id:str; server_id:str
    symbol:str; direction:str; volume:Decimal; timestamp:datetime; sequence:int; payload_hash:str
    evidence_class:EvidenceClass=EvidenceClass.B_LOCAL
    def __post_init__(self):
        if not all((self.order_id,self.intent_id,self.reservation_id,self.account_id,self.server_id,self.symbol,self.payload_hash)): raise ValueError("order identity fields required")
        _decimal(self.volume,"volume"); _aware(self.timestamp,"order timestamp")

@dataclass(frozen=True)
class PageEvidence:
    page_id:str; sequence:int; covered_start:datetime; covered_end:datetime; payload_hash:str

@dataclass(frozen=True)
class CompletenessEvidence:
    evidence_id:str; account_id:str; server_id:str; stream:str
    requested_start:datetime; requested_end:datetime; returned_start:datetime; returned_end:datetime
    expected_pages:int; pages:Tuple[PageEvidence,...]; completion_marker:str; final_sequence:int
    snapshot_timestamp:datetime
    @property
    def pages_received(self): return len(self.pages)
    @property
    def duplicate_page_ids(self):
        ids=[p.page_id for p in self.pages]; return len(ids)!=len(set(ids))

@dataclass(frozen=True)
class Reservation:
    intent_id:str; reservation_id:str; account_id:str; server_id:str; symbol:str
    direction:str; volume:Decimal; created_at:datetime; status:str; magic:int=2002

@dataclass(frozen=True)
class ReconciliationState:
    account_id:str; server_id:str; highwater:int; used_capture_hashes:Tuple[str,...]=()

@dataclass(frozen=True)
class ReconciliationCapture:
    account_id:str; server_id:str; captured_at:datetime; orders:Tuple[OrderEvidence,...]
    deals:Tuple[DealEvidence,...]; positions:Tuple[PositionEvidence,...]
    completeness:Tuple[CompletenessEvidence,...]; sequence:int; payload_hash:str

@dataclass(frozen=True)
class RolloverEvidence:
    evidence_id:str; account_id:str; server_id:str; prior_date:date; proposed_date:date
    broker_timestamp:datetime; sequence:int; payload_hash:str; evidence_class:EvidenceClass

@dataclass(frozen=True)
class DailyRiskState:
    account_id:str; server_id:str; broker_date:date; day_start_equity:Decimal
    apex_day_start_equity:Decimal; daily_locked:bool; executed_trades:int
    loss_streak:int; cooldown_until:Optional[datetime]

@dataclass(frozen=True)
class RealizedPnlEvidence:
    deal_id:str; account_id:str; server_id:str; magic:int; gross:Decimal; costs:Tuple[PnlComponent,...]
    timestamp:datetime; evidence_class:EvidenceClass

@dataclass(frozen=True)
class PositionCapture:
    account_id:str; server_id:str; positions:Tuple[PositionEvidence,...]
    completeness:CompletenessEvidence; sequence:int; payload_hash:str
