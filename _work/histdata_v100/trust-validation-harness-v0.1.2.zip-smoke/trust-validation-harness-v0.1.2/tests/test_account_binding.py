"""TVH-122: expected identity and stream are enforced at every consumer."""
from dataclasses import replace
from decimal import Decimal as D
from harness import synthetic_factory as f
from harness.completeness import validate_completeness
from harness.evidence import validate_deal_capture, validate_position_capture
from harness.integrity import digest
from harness.models import DailyRiskState, Outcome
from harness.ownership import classify_positions
from harness.pnl import validate_drawdown

A="SYNTH_ACCOUNT_001"; S="SYNTH_SERVER_001"
def rebound(rec,**updates):
    rec=replace(rec,**updates); rec=replace(rec,payload_hash=""); return replace(rec,payload_hash=digest(rec))
def expected(rec,stream): return validate_completeness(rec,expected_account=A,expected_server=S,expected_stream=stream)

def test_B01_correct_account_server_and_stream_accept():
    assert expected(f.complete_record("positions"),"positions").accepted

def test_B02_foreign_account_completeness_rejected():
    assert expected(rebound(f.complete_record("positions"),account_id="SYNTH_ACCOUNT_002"),"positions").outcome is Outcome.REJECT_ACCOUNT_MISMATCH

def test_B03_foreign_server_completeness_rejected():
    assert expected(rebound(f.complete_record("positions"),server_id="SYNTH_SERVER_002"),"positions").outcome is Outcome.REJECT_SERVER_MISMATCH

def test_B04_wrong_stream_completeness_rejected():
    assert expected(f.complete_record("deals"),"positions").outcome is Outcome.REJECT_STREAM_MISMATCH

def test_B05_position_consumer_checks_completeness_identity():
    cap=f.position_capture((),bad=None); comp=rebound(cap.completeness,account_id="SYNTH_ACCOUNT_002")
    cap=replace(cap,completeness=comp,payload_hash=""); cap=replace(cap,payload_hash=digest(cap))
    d=validate_position_capture(cap,expected_account=A,expected_server=S)
    assert d.outcome is Outcome.REJECT_ACCOUNT_MISMATCH and not d.accepted
    ownership=classify_positions("HEDGING","XAUUSD",cap,A,S)
    assert ownership.decision.outcome is Outcome.REJECT_ACCOUNT_MISMATCH

def test_B06_deal_history_consumer_checks_completeness_identity():
    cap=f.deal_capture(); cap=replace(cap,completeness=rebound(cap.completeness,server_id="SYNTH_SERVER_002"),payload_hash=""); cap=replace(cap,payload_hash=digest(cap))
    d=validate_deal_capture(cap,expected_account=A,expected_server=S)
    assert d.outcome is Outcome.REJECT_SERVER_MISMATCH and not d.accepted

def test_B07_drawdown_checks_position_completeness_binding():
    snap=f.account(); state=DailyRiskState(A,S,snap.broker_date,D("10000"),D("10000"),False,0,0,None)
    pos=f.position_capture(); comp=rebound(pos.completeness,account_id="SYNTH_ACCOUNT_002")
    pos=replace(pos,completeness=comp,payload_hash=""); pos=replace(pos,payload_hash=digest(pos))
    decision,_,_=validate_drawdown(snap,state,f.deal_capture(),pos,f.NOW)
    assert decision.outcome is Outcome.REJECT_ACCOUNT_MISMATCH and not decision.accepted

def test_B08_same_account_different_server_rejected():
    assert expected(rebound(f.complete_record("deals"),server_id="SYNTH_SERVER_002"),"deals").outcome is Outcome.REJECT_SERVER_MISMATCH

def test_B09_same_server_different_account_rejected():
    assert expected(rebound(f.complete_record("orders"),account_id="SYNTH_ACCOUNT_002"),"orders").outcome is Outcome.REJECT_ACCOUNT_MISMATCH

def test_B10_payload_changed_after_validation_rejected():
    pos=f.position(); changed=replace(pos,gross_floating=D("1"))
    d=validate_position_capture(f.position_capture((changed,)),expected_account=A,expected_server=S)
    assert d.outcome is Outcome.REJECT_TAMPERED_EVIDENCE and not d.accepted

def test_B11_payload_hash_mismatch_rejected():
    cap=f.position_capture(); cap=replace(cap,payload_hash="0"*64)
    d=validate_position_capture(cap,expected_account=A,expected_server=S)
    assert d.outcome is Outcome.REJECT_TAMPERED_EVIDENCE and not d.accepted

def test_B12_missing_expected_context_rejected():
    d=validate_completeness(f.complete_record("positions"),expected_account=None,expected_server=S,expected_stream="positions")
    assert d.outcome is Outcome.REJECT_MISSING_FIELD and not d.accepted
