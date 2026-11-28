"""TVH-121: durable, atomic, exactly-once synthetic reservation reconciliation."""
from dataclasses import replace
import sqlite3, threading
from harness import synthetic_factory as f
from harness.integrity import digest
from harness.models import Outcome
from harness.reservation import reconcile
from harness.state_store import AtomicReservationStore

ACC="SYNTH_ACCOUNT_001"; SRV="SYNTH_SERVER_001"
def call(store,res,capture,version):
    return reconcile(res,capture,store,expected_account=ACC,expected_server=SRV,expected_state_version=version)

def test_A01_first_valid_reconciliation_accepts_and_advances_version(tmp_path):
    store=AtomicReservationStore(tmp_path/"ledger.sqlite"); res=f.reservation(); cap=f.empty_capture(res)
    before=store.current_version(ACC,SRV); result=call(store,res,cap,before)
    assert result.outcome.value=="ACCEPT_FOR_SYNTHETIC_TEST" and result.accepted
    assert store.current_version(ACC,SRV)==before+1

def test_A02_same_capture_replay_rejected(tmp_path):
    store=AtomicReservationStore(tmp_path/"ledger.sqlite"); res=f.reservation(); cap=f.empty_capture(res)
    assert call(store,res,cap,0).accepted
    result=call(store,res,cap,0)
    assert result.outcome is Outcome.REJECT_REPLAY and not result.accepted
    assert store.current_version(ACC,SRV)==1

def test_A03_same_reservation_cannot_be_reconciled_again(tmp_path):
    store=AtomicReservationStore(tmp_path/"ledger.sqlite"); res=f.reservation()
    assert call(store,res,f.empty_capture(res),0).accepted
    second=f.empty_capture(res,sequence=2); second=replace(second,capture_id="SYNTH_CAPTURE_SECOND",payload_hash=""); second=replace(second,payload_hash=digest(second))
    result=call(store,res,second,1)
    assert result.outcome is Outcome.REJECT_REPLAY and not result.accepted
    assert store.current_version(ACC,SRV)==1

def test_A04_deal_id_cannot_be_reused_across_reservations(tmp_path):
    store=AtomicReservationStore(tmp_path/"ledger.sqlite"); r1=f.reservation(); deal=f.deal()
    deal=replace(deal,intent_id="SYNTH_OTHER_INTENT",reservation_id="SYNTH_OTHER_RESERVATION",payload_hash=""); deal=replace(deal,payload_hash=digest(deal))
    c1=f.empty_capture(r1); c1=replace(c1,deals=(deal,),payload_hash=""); c1=replace(c1,payload_hash=digest(c1))
    assert call(store,r1,c1,0).accepted
    r2=f.reservation(intent_id="SYNTH_INTENT_002",reservation_id="SYNTH_RESERVATION_002")
    c2=f.empty_capture(r2,sequence=2); c2=replace(c2,deals=(deal,),capture_id="SYNTH_CAPTURE_002",payload_hash=""); c2=replace(c2,payload_hash=digest(c2))
    result=call(store,r2,c2,1)
    assert result.outcome is Outcome.REJECT_CONFLICT and not result.accepted
    assert store.current_version(ACC,SRV)==1

def test_A05_same_capture_id_with_altered_payload_rejected_as_tampering(tmp_path):
    store=AtomicReservationStore(tmp_path/"ledger.sqlite"); res=f.reservation(); first=f.empty_capture(res)
    assert call(store,res,first,0).accepted
    altered=replace(first,sequence=2,payload_hash=""); altered=replace(altered,payload_hash=digest(altered))
    result=call(store,res,altered,1)
    assert result.outcome is Outcome.REJECT_TAMPERED_EVIDENCE and not result.accepted
    assert store.current_version(ACC,SRV)==1

def test_A06_replay_after_store_restart_rejected(tmp_path):
    db=tmp_path/"ledger.sqlite"; res=f.reservation(); cap=f.empty_capture(res)
    assert call(AtomicReservationStore(db),res,cap,0).accepted
    restarted=AtomicReservationStore(db)
    result=call(restarted,res,cap,0)
    assert result.outcome is Outcome.REJECT_REPLAY and not result.accepted
    assert restarted.current_version(ACC,SRV)==1

def test_A07_failed_validation_does_not_consume_or_advance_state(tmp_path):
    store=AtomicReservationStore(tmp_path/"ledger.sqlite"); res=f.reservation(); cap=f.empty_capture(res)
    bad=reconcile(res,cap,store,expected_account=ACC,expected_server=SRV,expected_state_version=0,reference="SYNTH_FABRICATED_REFERENCE")
    assert bad.outcome is Outcome.REJECT_CONFLICT and not bad.accepted
    assert store.current_version(ACC,SRV)==0
    assert call(store,res,cap,0).accepted

def test_A08_two_competing_attempts_accept_at_most_one(tmp_path):
    db=tmp_path/"ledger.sqlite"; stores=[AtomicReservationStore(db),AtomicReservationStore(db)]
    res=f.reservation(); cap=f.empty_capture(res); barrier=threading.Barrier(2); results=[]; errors=[]
    def worker(store):
        try:
            barrier.wait(); results.append(call(store,res,cap,0))
        except Exception as exc: errors.append(type(exc).__name__)
    threads=[threading.Thread(target=worker,args=(s,)) for s in stores]
    [t.start() for t in threads]; [t.join(timeout=10) for t in threads]
    assert not errors and all(not t.is_alive() for t in threads)
    assert sum(r.accepted for r in results)==1
    assert sorted(r.outcome.value for r in results)==sorted(["ACCEPT_FOR_SYNTHETIC_TEST","REJECT_REPLAY"])
    assert stores[0].current_version(ACC,SRV)==1

def test_A09_restoring_older_sqlite_snapshot_is_detected_by_external_checkpoint(tmp_path):
    db=tmp_path/"ledger.sqlite"; snapshot=tmp_path/"old.sqlite"; store=AtomicReservationStore(db)
    with sqlite3.connect(db) as source, sqlite3.connect(snapshot) as target: source.backup(target)
    res=f.reservation(); assert call(store,res,f.empty_capture(res),0).accepted
    with sqlite3.connect(snapshot) as source, sqlite3.connect(db) as target: source.backup(target)
    recovered=AtomicReservationStore(db); newer=f.empty_capture(res,sequence=2); newer=replace(newer,capture_id="SYNTH_CAPTURE_AFTER_RESTORE",payload_hash=""); newer=replace(newer,payload_hash=digest(newer))
    result=call(recovered,res,newer,0)
    assert result.outcome is Outcome.REJECT_STATE_ROLLBACK and not result.accepted
    assert recovered.current_version(ACC,SRV)==0

def test_A10_foreign_account_and_server_evidence_rejected(tmp_path):
    store=AtomicReservationStore(tmp_path/"ledger.sqlite"); res=f.reservation()
    foreign=f.empty_capture(res); foreign=replace(foreign,account_id="SYNTH_ACCOUNT_002",payload_hash=""); foreign=replace(foreign,payload_hash=digest(foreign))
    account_result=call(store,res,foreign,0)
    assert account_result.outcome is Outcome.REJECT_ACCOUNT_MISMATCH and not account_result.accepted
    foreign=f.empty_capture(res); foreign=replace(foreign,server_id="SYNTH_SERVER_002",payload_hash=""); foreign=replace(foreign,payload_hash=digest(foreign))
    server_result=call(store,res,foreign,0)
    assert server_result.outcome is Outcome.REJECT_SERVER_MISMATCH and not server_result.accepted
    assert store.current_version(ACC,SRV)==0
