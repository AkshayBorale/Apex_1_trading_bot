from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D
from pathlib import Path
import subprocess, sys

from harness.models import *
from harness import synthetic_factory as f
from harness.scenario_catalog import SCENARIOS
from harness.completeness import validate_completeness
from harness.ownership import classify_positions
from harness.costs import validate_costs, FxConversion
from harness.reservation import reconcile
from harness.state_store import AtomicReservationStore
from harness.rollover import RolloverState, SyntheticCalendar, validate_rollover
from harness.sequence_store import SyntheticSequenceStore, SequenceRecord, Checkpoint, accept_record
from harness.pnl import validate_drawdown
from harness.freshness import validate_freshness
from harness.audit import replacement_together_scenario
from harness.integrity import digest


def test_catalog_ids_are_unique_and_expected():
    assert len({s.scenario_id for s in SCENARIOS}) == len(SCENARIOS)
    assert {"B15","B33","C02","D04","E08","H12"} <= {s.scenario_id for s in SCENARIOS}


def test_B15_fresh_btc_does_not_mask_stale_eth():
    btc=f.account(evidence_id="BTC",currency="USD")
    eth=f.account(evidence_id="ETH",currency="USD",timestamp=f.NOW-timedelta(hours=1))
    d=validate_freshness((btc,eth),f.NOW,expected_account="SYNTH_ACCOUNT_001",expected_server="SYNTH_SERVER_001",max_age_seconds=60,expected_stream="account")
    assert d.outcome is Outcome.REJECT_STALE and not d.accepted


def test_B33_restart_accepts_higher_then_rejects_replayed_lower_sequence(tmp_path):
    path=tmp_path/"seq.json"
    first=SyntheticSequenceStore(path)
    assert accept_record(first,SequenceRecord("A","S","orders","e1",1,"h1",EvidenceClass.B_LOCAL)).accepted
    first.stop()
    restarted=SyntheticSequenceStore(path)
    higher=SequenceRecord("A","S","orders","e2",2,"h2",EvidenceClass.B_LOCAL)
    assert accept_record(restarted,higher).accepted
    restarted.stop()
    after_restart=SyntheticSequenceStore(path)
    replay=SequenceRecord("A","S","orders","e1",1,"h1",EvidenceClass.B_LOCAL)
    d=accept_record(after_restart,replay)
    assert d.outcome is Outcome.REJECT_REPLAY and not d.accepted


def test_C02_v011_only_fabricated_reference_is_rejected(tmp_path):
    r=f.reservation(); c=f.empty_capture(r)
    store=AtomicReservationStore(tmp_path/"c02.sqlite")
    d=reconcile(r,c,store,expected_account=r.account_id,expected_server=r.server_id,expected_state_version=0,reference="caller-made-valid")
    assert d.outcome is Outcome.REJECT_CONFLICT and not d.accepted


def test_D04_v011_caller_date_cannot_override_valid_rollover():
    state=RolloverState("SYNTH_ACCOUNT_001","SYNTH_SERVER_001",f.date(2026,1,5),1,frozenset())
    ev=f.rollover()
    cal=SyntheticCalendar(frozenset({(ev.prior_date,ev.proposed_date)}))
    d=validate_rollover(state,ev,cal,f.NOW,caller_proposed_date=ev.proposed_date+timedelta(days=1))
    assert d.outcome is Outcome.REJECT_DATE_ROLLOVER and not d.accepted


def test_E08_caller_floating_value_cannot_override_derived_value():
    snap=f.account(floating_pnl=D("10")); state=DailyRiskState(snap.account_id,snap.server_id,snap.broker_date,D("10000"),D("10000"),False,0,0,None)
    capture=f.position_capture((f.position(gross=D("10")),))
    d,_,_=validate_drawdown(snap,state,f.deal_capture(),capture,f.NOW,caller_floating_pnl=D("99"))
    assert d.outcome is Outcome.REJECT_CONFLICT and not d.accepted


def test_H12_replacing_db_and_key_does_not_establish_origin():
    local_integrity,origin=replacement_together_scenario()
    assert local_integrity is True
    assert origin.outcome is Outcome.REJECT_UNTRUSTED and not origin.accepted


def test_completeness_checks_pages_ranges_markers_and_ids_independently():
    ctx=dict(expected_account="SYNTH_ACCOUNT_001",expected_server="SYNTH_SERVER_001",expected_stream="orders")
    assert validate_completeness(f.complete_record("orders"),**ctx).accepted
    assert validate_completeness(f.complete_record("orders",bad="id_only"),**ctx).outcome is Outcome.REJECT_INVALID_SEQUENCE
    assert validate_completeness(f.complete_record("orders",pages=2,bad="missing_page"),**ctx).outcome is Outcome.REJECT_INVALID_SEQUENCE
    assert validate_completeness(f.complete_record("orders",pages=2,bad="duplicate_page"),**ctx).outcome is Outcome.REJECT_REPLAY
    assert validate_completeness(f.complete_record("orders",bad="range"),**ctx).outcome is Outcome.REJECT_INVALID_COMPLETENESS
    assert validate_completeness(f.complete_record("orders",bad="marker"),**ctx).outcome is Outcome.REJECT_INVALID_COMPLETENESS
    assert validate_completeness(f.complete_record("orders",bad="foreign"),**ctx).outcome is Outcome.REJECT_ACCOUNT_MISMATCH


def test_ownership_hedging_and_netting_are_distinct():
    foreign=f.position(magic=1001)
    own=f.position(magic=2002,id="OWN")
    foreign_other=f.position(magic=0,id="OTHER",symbol="EURUSD")
    cap=f.position_capture((foreign,))
    assert classify_positions("HEDGING","XAUUSD",cap,cap.account_id,cap.server_id).may_open
    assert not classify_positions("NETTING","XAUUSD",cap,cap.account_id,cap.server_id).may_open
    assert classify_positions("NETTING","XAUUSD",f.position_capture((foreign_other,)),cap.account_id,cap.server_id).may_open
    assert not classify_positions("HEDGING","XAUUSD",f.position_capture((own,)),cap.account_id,cap.server_id).may_open
    assert classify_positions("mystery","XAUUSD",cap,cap.account_id,cap.server_id).decision.outcome is Outcome.REJECT_UNSAFE_RISK
    unknown=replace(foreign,magic=None)
    assert classify_positions("HEDGING","XAUUSD",f.position_capture((unknown,)),cap.account_id,cap.server_id).decision.outcome is Outcome.REJECT_UNTRUSTED
    assert classify_positions("HEDGING","XAUUSD",f.position_capture((foreign,),bad="marker"),cap.account_id,cap.server_id).decision.outcome is Outcome.REJECT_INVALID_COMPLETENESS


def comp(cid, amount, category="commission", currency="USD", source=None, attribution=None, inclusion=CostInclusion.EXPLICIT):
    return PnlComponent(cid,category,D(amount),currency,source or cid,attribution or cid,inclusion)


def test_costs_enforce_identity_without_rejecting_equal_amounts():
    now=f.NOW
    dup=validate_costs((comp("x","1"),comp("x","1")),"USD",now)[0]
    assert dup.outcome is Outcome.REJECT_COST_MISMATCH
    equal=validate_costs((comp("x","1"),comp("y","1")),"USD",now)
    assert equal[0].accepted and equal[1]==D("2")
    included=comp("spread","2","spread",inclusion=CostInclusion.ALREADY_IN_EXECUTION_PRICE)
    assert validate_costs((included,),"USD",now)[1]==D("0")
    missing=comp("fx","2",currency="EUR")
    assert validate_costs((missing,),"USD",now)[0].outcome is Outcome.REJECT_UNSUPPORTED_CURRENCY
    fx=FxConversion("EUR","USD",D("1.1"),now,"fx")
    assert validate_costs((missing,),"USD",now,(fx,))[1]==D("2.2")
    inverse=FxConversion("USD","EUR",D("1.1"),now,"fx")
    assert validate_costs((missing,),"USD",now,(inverse,))[1]==D("2")/D("1.1")
    wrong=FxConversion("USD","GBP",D("1.1"),now,"fx")
    assert validate_costs((missing,),"USD",now,(wrong,))[0].outcome is Outcome.REJECT_UNSUPPORTED_CURRENCY


def test_reservation_requires_complete_independent_capture_and_rejects_match(tmp_path):
    r=f.reservation(); store=AtomicReservationStore(tmp_path/"reservation-valid.sqlite")
    assert reconcile(r,f.empty_capture(r),store,expected_account=r.account_id,expected_server=r.server_id,expected_state_version=0).accepted
    matched=OrderEvidence("o","SYNTH_INTENT_001",r.reservation_id,r.account_id,r.server_id,r.symbol,r.direction,r.volume,f.NOW,1,"")
    matched=replace(matched,payload_hash=digest(matched))
    c=f.empty_capture(r); c=replace(c,orders=(matched,),payload_hash="")
    c=replace(c,payload_hash=digest(c))
    assert reconcile(r,c,store,expected_account=r.account_id,expected_server=r.server_id,expected_state_version=1).outcome is Outcome.REJECT_CONFLICT
    assert reconcile(r,f.empty_capture(r,bad_stream="missing_page"),store,expected_account=r.account_id,expected_server=r.server_id,expected_state_version=1).outcome is Outcome.REJECT_INVALID_COMPLETENESS
    matched_position=f.position(intent_id=r.intent_id,reservation_id=r.reservation_id)
    c=f.empty_capture(r); c=replace(c,positions=(matched_position,),payload_hash="")
    c=replace(c,payload_hash=digest(c))
    assert reconcile(r,c,store,expected_account=r.account_id,expected_server=r.server_id,expected_state_version=1).outcome is Outcome.REJECT_CONFLICT


def test_sequence_store_replay_gap_and_backup_anchor(tmp_path):
    path=tmp_path/"state.json"; store=SyntheticSequenceStore(path)
    gap=SequenceRecord("A","S","orders","e2",2,"h2",EvidenceClass.B_LOCAL)
    assert accept_record(store,gap).outcome is Outcome.REJECT_SEQUENCE_GAP
    one=SequenceRecord("A","S","orders","e1",1,"h1",EvidenceClass.B_LOCAL)
    assert accept_record(store,one).accepted
    stale=Checkpoint("A","S","orders",0,"old")
    two=SequenceRecord("A","S","orders","e2",2,"h2",EvidenceClass.B_LOCAL)
    assert accept_record(store,two,recovery_anchor=stale).outcome is Outcome.REJECT_AUDIT_FAILURE


def test_rollover_sequence_calendar_and_evidence_class():
    ev=f.rollover(); state=RolloverState(ev.account_id,ev.server_id,ev.prior_date,1,frozenset())
    cal=SyntheticCalendar(frozenset({(ev.prior_date,ev.proposed_date)}))
    assert validate_rollover(state,ev,cal,f.NOW).accepted
    assert validate_rollover(state,ev,SyntheticCalendar(frozenset()),f.NOW).outcome is Outcome.REJECT_DATE_ROLLOVER
    assert validate_rollover(state,replace(ev,evidence_class=EvidenceClass.D_CALLER),cal,f.NOW).outcome is Outcome.REJECT_UNTRUSTED


def test_drawdown_derives_pnl_and_checks_threshold_and_duplicate_cost():
    snap=f.account(floating_pnl=D("-200")); state=DailyRiskState(snap.account_id,snap.server_id,snap.broker_date,D("10000"),D("10000"),False,0,0,None)
    pos=f.position(gross=D("-200")); cap=f.position_capture((pos,))
    d,_,_=validate_drawdown(snap,state,f.deal_capture(),cap,f.NOW)
    assert d.outcome is Outcome.REJECT_UNSAFE_RISK
    repeated=comp("same","1")
    pos=f.position(gross=D("0"),costs=(repeated,repeated)); cap=f.position_capture((pos,))
    d,_,_=validate_drawdown(snap,state,f.deal_capture(),cap,f.NOW)
    assert d.outcome is Outcome.REJECT_COST_MISMATCH


def test_missing_reconciliation_state_and_cross_account_position_fail_closed():
    r=f.reservation(); capture=f.empty_capture(r)
    assert reconcile(r,capture,None,expected_account=r.account_id,expected_server=r.server_id,expected_state_version=0).outcome is Outcome.REJECT_AUDIT_FAILURE
    foreign=replace(f.position(),account_id="SYNTH_ACCOUNT_999")
    ownership=classify_positions("HEDGING","XAUUSD",f.position_capture((foreign,)),"SYNTH_ACCOUNT_001","SYNTH_SERVER_001")
    assert ownership.decision.outcome is Outcome.REJECT_ACCOUNT_MISMATCH


def test_HED01_hedging_apex_only_is_owned():
    p=f.position(magic=2002); cap=f.position_capture((p,))
    result=classify_positions("HEDGING","XAUUSD",cap,cap.account_id,cap.server_id)
    assert result.decision.accepted and len(result.apex_positions)==1 and not result.foreign_target


def test_HED02_hedging_magic_1001_target_is_foreign_not_apex():
    p=f.position(magic=1001); cap=f.position_capture((p,))
    result=classify_positions("HEDGING","XAUUSD",cap,cap.account_id,cap.server_id)
    assert result.decision.accepted and not result.apex_positions and result.foreign_target==(p,)


def test_HED03_hedging_magic_zero_target_is_foreign_not_apex():
    p=f.position(magic=0); cap=f.position_capture((p,))
    result=classify_positions("HEDGING","XAUUSD",cap,cap.account_id,cap.server_id)
    assert result.decision.accepted and not result.apex_positions and result.foreign_target==(p,)


def test_HED04_hedging_foreign_other_symbol_does_not_block():
    p=f.position(magic=1001,symbol="EURUSD"); cap=f.position_capture((p,))
    result=classify_positions("HEDGING","XAUUSD",cap,cap.account_id,cap.server_id)
    assert result.decision.accepted and result.foreign_other_symbols==(p,)


def test_NET01_netting_magic_1001_target_rejects():
    cap=f.position_capture((f.position(magic=1001),))
    result=classify_positions("NETTING","XAUUSD",cap,cap.account_id,cap.server_id)
    assert result.decision.outcome is Outcome.REJECT_UNSAFE_RISK and not result.decision.accepted


def test_NET02_netting_magic_zero_target_rejects():
    cap=f.position_capture((f.position(magic=0),))
    result=classify_positions("NETTING","XAUUSD",cap,cap.account_id,cap.server_id)
    assert result.decision.outcome is Outcome.REJECT_UNSAFE_RISK and not result.decision.accepted


def test_NET03_netting_foreign_other_symbol_does_not_reject_target():
    cap=f.position_capture((f.position(magic=1001,symbol="EURUSD"),))
    result=classify_positions("NETTING","XAUUSD",cap,cap.account_id,cap.server_id)
    assert result.decision.accepted and not result.foreign_target and len(result.foreign_other_symbols)==1


def test_HED05_missing_ownership_metadata_rejects():
    cap=f.position_capture((f.position(magic=None),))
    result=classify_positions("HEDGING","XAUUSD",cap,cap.account_id,cap.server_id)
    assert result.decision.outcome is Outcome.REJECT_UNTRUSTED and not result.decision.accepted


def test_COST01_same_commission_twice_rejects_by_component_identity():
    commission=comp("commission-17","2","commission",source="deal-17",attribution="position-7")
    d,_=validate_costs((commission,commission),"USD",f.NOW)
    assert d.outcome is Outcome.REJECT_COST_MISMATCH and not d.accepted


def test_COST02_same_swap_twice_rejects_by_component_identity():
    swap=comp("swap-9","0.5","swap",source="deal-9",attribution="position-7")
    d,_=validate_costs((swap,swap),"USD",f.NOW)
    assert d.outcome is Outcome.REJECT_COST_MISMATCH and not d.accepted


def test_COST04_slippage_already_in_execution_price_is_not_double_counted():
    slippage=comp("slip-1","1.25","slippage",inclusion=CostInclusion.ALREADY_IN_EXECUTION_PRICE)
    d,total=validate_costs((slippage,),"USD",f.NOW)
    assert d.accepted and total==D("0")


def test_SEQ01_same_sequence_different_hash_rejects_conflict():
    store=SyntheticSequenceStore(Path("trust-validation-harness-v0.1.1/reports/sequence-conflict.json"))
    try:
        assert accept_record(store,SequenceRecord("A","S","orders","a",1,"hash-a",EvidenceClass.B_LOCAL)).accepted
        d=accept_record(store,SequenceRecord("A","S","orders","b",1,"hash-b",EvidenceClass.B_LOCAL))
        assert d.outcome is Outcome.REJECT_CONFLICT and not d.accepted
    finally:
        store.path.unlink(missing_ok=True)


def test_SEQ02_duplicate_sequence_identity_rejects():
    import tempfile
    with tempfile.TemporaryDirectory(dir="trust-validation-harness-v0.1.1/reports") as temp:
        store=SyntheticSequenceStore(Path(temp)/"state.json")
        rec=SequenceRecord("A","S","orders","a",1,"hash-a",EvidenceClass.B_LOCAL)
        assert accept_record(store,rec).accepted
        d=accept_record(store,rec)
        assert d.outcome is Outcome.REJECT_REPLAY and not d.accepted


def test_SEQ03_sequence_state_for_another_account_rejects():
    import tempfile
    with tempfile.TemporaryDirectory(dir="trust-validation-harness-v0.1.1/reports") as temp:
        store=SyntheticSequenceStore(Path(temp)/"state.json")
        rec=SequenceRecord("A","S","orders","a",1,"hash-a",EvidenceClass.B_LOCAL)
        assert accept_record(store,rec).accepted
        d=accept_record(store,SequenceRecord("B","S","orders","b",2,"hash-b",EvidenceClass.B_LOCAL))
        assert d.outcome is Outcome.REJECT_ACCOUNT_MISMATCH and not d.accepted


def test_SEQ04_missing_state_after_restart_rejects_gap():
    import tempfile
    with tempfile.TemporaryDirectory(dir="trust-validation-harness-v0.1.1/reports") as temp:
        path=Path(temp)/"state.json"; first=SyntheticSequenceStore(path)
        assert accept_record(first,SequenceRecord("A","S","orders","a",1,"hash-a",EvidenceClass.B_LOCAL)).accepted
        first.stop(); path.unlink()
        restarted=SyntheticSequenceStore(path)
        higher=SequenceRecord("A","S","orders","b",3,"hash-b",EvidenceClass.B_LOCAL)
        d=accept_record(restarted,higher)
        assert d.outcome is Outcome.REJECT_SEQUENCE_GAP and not d.accepted


def test_SEQ05_recovery_from_older_backup_rejects():
    import tempfile
    with tempfile.TemporaryDirectory(dir="trust-validation-harness-v0.1.1/reports") as temp:
        path=Path(temp)/"state.json"; store=SyntheticSequenceStore(path)
        rec=SequenceRecord("A","S","orders","a",1,"hash-a",EvidenceClass.B_LOCAL)
        assert accept_record(store,rec).accepted
        old=Checkpoint("A","S","orders",0,"old-hash",())
        d=accept_record(store,SequenceRecord("A","S","orders","b",2,"hash-b",EvidenceClass.B_LOCAL),recovery_anchor=old)
        assert d.outcome is Outcome.REJECT_AUDIT_FAILURE and not d.accepted



def test_COST03_spread_included_in_execution_price_is_excluded():
    spread=comp("spread-1","3","spread",inclusion=CostInclusion.ALREADY_IN_EXECUTION_PRICE)
    decision,total=validate_costs((spread,),"USD",f.NOW)
    assert decision.accepted and total==D("0")
