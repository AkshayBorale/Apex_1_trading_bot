from datetime import datetime,date,timedelta,timezone
from dataclasses import replace
from decimal import Decimal as D
from .models import *
from .completeness import MARKER
from .integrity import digest

UTC=timezone.utc
NOW=datetime(2026,1,5,12,0,tzinfo=UTC)
START=NOW-timedelta(hours=2)
HASH="a"*64

def complete_record(stream,*,pages=1,account_id="SYNTH_ACCOUNT_001",server_id="SYNTH_SERVER_001",bad=None):
    page_rows=[]
    for i in range(1,pages+1):
        left=START+(NOW-START)*(i-1)/pages; right=START+(NOW-START)*i/pages
        page_rows.append(PageEvidence(f"SYNTH_{stream.upper()}_PAGE_{i:03}",i,left,right,hashlib_sha(f"{stream}{i}")))
    rec=CompletenessEvidence(f"SYNTH_COMPLETE_{stream.upper()}",account_id,server_id,stream,START,NOW,START,NOW,pages,tuple(page_rows),MARKER,pages,NOW)
    rec=replace(rec,payload_hash=digest(rec))
    if bad=="id_only": return replace(rec,returned_start=NOW,returned_end=NOW,pages=(),expected_pages=0,completion_marker="",final_sequence=0)
    if bad=="missing_page": return replace(rec,pages=rec.pages[:-1])
    if bad=="duplicate_page": return replace(rec,pages=(rec.pages[0],replace(rec.pages[-1],page_id=rec.pages[0].page_id)))
    if bad=="range": return replace(rec,returned_start=NOW-timedelta(minutes=1))
    if bad=="marker": return replace(rec,completion_marker="")
    if bad=="foreign": return replace(rec,account_id="SYNTH_ACCOUNT_999")
    return rec

def hashlib_sha(value):
    import hashlib
    return hashlib.sha256(value.encode()).hexdigest()

def account(**kw):
    data=dict(evidence_id="SYNTH_ACCOUNT_EVIDENCE_001",account_id="SYNTH_ACCOUNT_001",server_id="SYNTH_SERVER_001",currency="USD",balance=D("10000"),equity=D("10000"),floating_pnl=D("0"),timestamp=NOW,broker_date=date(2026,1,5),sequence=1,payload_hash=HASH,evidence_class=EvidenceClass.B_LOCAL)
    data.update(kw); rec=AccountSnapshot(**data)
    if "payload_hash" not in kw: rec=replace(rec,payload_hash=digest(rec))
    return rec

def position(symbol="XAUUSD",magic=2002,*,id="SYNTH_POS_001",account_id="SYNTH_ACCOUNT_001",server_id="SYNTH_SERVER_001",gross=D("0"),costs=(),intent_id=None,reservation_id=None):
    rec=PositionEvidence(id,account_id,server_id,symbol,"BUY",D("0.01"),magic,gross,tuple(costs),NOW,1,"",EvidenceClass.B_LOCAL,intent_id,reservation_id)
    return replace(rec,payload_hash=digest(rec))

def position_capture(positions=(),*,account_id="SYNTH_ACCOUNT_001",server_id="SYNTH_SERVER_001",bad=None):
    c=complete_record("positions",account_id=account_id,server_id=server_id,bad=bad)
    rec=PositionCapture(account_id,server_id,tuple(positions),c,1,"",captured_at=NOW)
    return replace(rec,payload_hash=digest(rec))

def reservation(**kw):
    data=dict(intent_id="SYNTH_INTENT_001",reservation_id="SYNTH_RESERVATION_001",account_id="SYNTH_ACCOUNT_001",server_id="SYNTH_SERVER_001",symbol="XAUUSD",direction="BUY",volume=D("0.01"),created_at=START,status="AMBIGUOUS")
    data.update(kw); return Reservation(**data)

def empty_capture(res=None,*,bad_stream=None,sequence=1):
    res=res or reservation()
    comps=tuple(complete_record(s,account_id=res.account_id,server_id=res.server_id,bad=bad_stream if s=="orders" else None) for s in ("orders","deals","positions"))
    capture=ReconciliationCapture(res.account_id,res.server_id,NOW,(),(),(),comps,sequence,"",f"SYNTH_CAPTURE_{sequence:03}")
    return replace(capture,payload_hash=digest(capture))

def deal_capture(deals=(),*,account_id="SYNTH_ACCOUNT_001",server_id="SYNTH_SERVER_001",bad=None):
    comp=complete_record("deals",account_id=account_id,server_id=server_id,bad=bad)
    rec=DealCapture(account_id,server_id,tuple(deals),comp,1,"",captured_at=NOW)
    return replace(rec,payload_hash=digest(rec))

def deal(*,id="SYNTH_DEAL_001",account_id="SYNTH_ACCOUNT_001",server_id="SYNTH_SERVER_001",timestamp=NOW,gross=D("0"),costs=(),magic=2002):
    rec=DealEvidence(id,"SYNTH_ORDER_001",None,"SYNTH_INTENT_001","SYNTH_RESERVATION_001",account_id,server_id,"XAUUSD","BUY",D("0.01"),timestamp,1,"",EvidenceClass.B_LOCAL,gross,magic,tuple(costs))
    return replace(rec,payload_hash=digest(rec))

def market_data(symbol,*,timestamp=NOW,stream="tick",account_id="SYNTH_ACCOUNT_001",server_id="SYNTH_SERVER_001",id=None):
    rec=MarketDataEvidence(id or f"SYNTH_{symbol}_{stream.upper()}_001",account_id,server_id,stream,symbol,timestamp,1,"")
    return replace(rec,payload_hash=digest(rec))

def rollover(**kw):
    data=dict(evidence_id="SYNTH_ROLLOVER_001",account_id="SYNTH_ACCOUNT_001",server_id="SYNTH_SERVER_001",prior_date=date(2026,1,5),proposed_date=date(2026,1,6),broker_timestamp=NOW,sequence=2,payload_hash=HASH,evidence_class=EvidenceClass.B_LOCAL)
    data.update(kw); rec=RolloverEvidence(**data); return replace(rec,payload_hash=digest(rec))
