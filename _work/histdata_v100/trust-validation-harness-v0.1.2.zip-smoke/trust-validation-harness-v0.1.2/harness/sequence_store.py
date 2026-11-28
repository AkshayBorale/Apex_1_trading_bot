"""Test-only local persistence; files are temporary and stay under v0.1.1."""
from dataclasses import dataclass
import json, os
from pathlib import Path
from .models import EvidenceClass,Outcome,decide

@dataclass(frozen=True)
class SequenceRecord:
    account_id:str; server_id:str; stream:str; evidence_id:str; sequence:int
    payload_hash:str; evidence_class:EvidenceClass
@dataclass(frozen=True)
class Checkpoint:
    account_id:str; server_id:str; stream:str; highwater:int; payload_hash:str
    evidence_ids:tuple=()

class SyntheticSequenceStore:
    def __init__(self,path): self.path=Path(path)
    def load(self):
        if not self.path.exists(): return None
        d=json.loads(self.path.read_text(encoding="utf-8")); d["evidence_ids"]=tuple(d.get("evidence_ids",()))
        return Checkpoint(**d)
    def save(self,state):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        temp=self.path.with_suffix(self.path.suffix+".pending")
        temp.write_text(json.dumps({**state.__dict__,"evidence_ids":list(state.evidence_ids)},sort_keys=True),encoding="utf-8")
        os.replace(temp,self.path)
    def stop(self): pass

def accept_record(store,record,*,recovery_anchor=None):
    if record.evidence_class is not EvidenceClass.B_LOCAL: return decide(Outcome.REJECT_UNTRUSTED)
    if not all((record.account_id,record.server_id,record.stream,record.evidence_id,record.payload_hash)) or record.sequence<1:
        return decide(Outcome.REJECT_INCOMPLETE)
    state=store.load()
    if state is None:
        if recovery_anchor is not None and recovery_anchor.highwater>0: return decide(Outcome.REJECT_AUDIT_FAILURE)
        if record.sequence!=1: return decide(Outcome.REJECT_SEQUENCE_GAP)
        store.save(Checkpoint(record.account_id,record.server_id,record.stream,1,record.payload_hash,(record.evidence_id,))); return decide()
    if state.account_id!=record.account_id: return decide(Outcome.REJECT_ACCOUNT_MISMATCH)
    if state.server_id!=record.server_id: return decide(Outcome.REJECT_SERVER_MISMATCH)
    if state.stream!=record.stream: return decide(Outcome.REJECT_CONFLICT)
    if recovery_anchor is not None and state!=recovery_anchor: return decide(Outcome.REJECT_AUDIT_FAILURE)
    if record.evidence_id in state.evidence_ids: return decide(Outcome.REJECT_REPLAY)
    if record.sequence==state.highwater:
        return decide(Outcome.REJECT_REPLAY if record.payload_hash==state.payload_hash else Outcome.REJECT_CONFLICT)
    if record.sequence<state.highwater: return decide(Outcome.REJECT_REPLAY)
    if record.sequence!=state.highwater+1: return decide(Outcome.REJECT_SEQUENCE_GAP)
    store.save(Checkpoint(state.account_id,state.server_id,state.stream,record.sequence,record.payload_hash,state.evidence_ids+(record.evidence_id,)))
    return decide()
