#!/usr/bin/env python3
"""Controlled mutations on disposable source copies; original source is never changed."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT=Path(__file__).resolve().parents[1]
REPO=ROOT.parents[1]
PROBES=[
 ("R01_signature_verification","recovery.py","Ed25519PublicKey.from_public_bytes(key.public_key).verify(signature, canonical_permit_bytes(permit))","pass","tests/recovery/test_recovery_state_machine.py::RecoveryAuthorizationTests::test_required_signature_mutations_and_scope_bindings_fail_closed"),
 ("R01_issuer_check","recovery.py","if permit.issuer_id != expected_issuer:","if False and permit.issuer_id != expected_issuer:","tests/recovery/test_recovery_state_machine.py::RecoveryAuthorizationTests::test_trusted_key_cannot_sign_for_another_issuer_even_when_signature_is_valid"),
 ("R01_nonce_uniqueness","replay.py","nonce_used = c.execute(\"SELECT 1 FROM recovery_nonces WHERE nonce=? OR permit_id=?\", (permit.nonce, permit.permit_id)).fetchone() is not None","nonce_used = False","tests/recovery/test_recovery_state_machine.py::RecoveryAuthorizationTests::test_replayed_nonce_and_reused_permit_are_persistently_rejected"),
 ("R02_positive_volume_check","schema.py","number > 0 and number <= SYNTHETIC_VOLUME_MAX","number >= 0 and number <= SYNTHETIC_VOLUME_MAX","tests/volume/test_volume_validation.py::VolumeValidationTests::test_invalid_volume_values_rejected_with_stable_volume_code"),
 ("R03_current_day_date_equality","freshness.py","if broker_date != expected_date:","if broker_date > expected_date:","tests/broker_date/test_broker_date_policy.py::BrokerDatePolicyTests::test_current_date_match_passes_and_any_previous_day_fails"),
 ("R03_historical_risk_purpose","freshness.py","if consumer_purpose == \"CURRENT_RISK\":","if False and consumer_purpose == \"CURRENT_RISK\":","tests/broker_date/test_broker_date_policy.py::BrokerDatePolicyTests::test_historical_data_cannot_authorize_current_risk_or_current_surfaces"),
 ("R04_evidence_id_uniqueness","MULTI","if envelope.evidence_id in prior_state.evidence_ids:","if False and envelope.evidence_id in prior_state.evidence_ids:","tests/replay_v101/test_unchanged_snapshots.py::UnchangedSnapshotReplayTests::test_exact_envelope_evidence_id_capture_id_and_old_restart_replay_are_rejected"),
 ("R04_capture_id_uniqueness","MULTI","if envelope.capture_id in prior_state.capture_ids:","if False and envelope.capture_id in prior_state.capture_ids:","tests/replay_v101/test_unchanged_snapshots.py::UnchangedSnapshotReplayTests::test_new_id_old_capture_and_new_capture_reused_id_are_both_rejected"),
 ("R04_sequence_progression","MULTI","elif envelope.sequence_number != prior_state.high_watermark + 1:","elif False and envelope.sequence_number != prior_state.high_watermark + 1:","tests/replay_v101/test_unchanged_snapshots.py::UnchangedSnapshotReplayTests::test_sequence_gap_is_rejected_and_state_does_not_advance"),
 ("R05_key_validity_windows","recovery.py","if now < key_from:\n            return FailureCode.RECOVERY_KEY_NOT_YET_VALID","if False and now < key_from:\n            return FailureCode.RECOVERY_KEY_NOT_YET_VALID" ,"tests/recovery/test_recovery_state_machine.py::RecoveryKeyRegistryTests::test_key_validity_and_permit_validity_windows_are_independent"),
 ("R05_issuer_key_binding","recovery.py","if permit.issuer_id != expected_issuer:","if False and permit.issuer_id != expected_issuer:","tests/recovery/test_recovery_state_machine.py::RecoveryAuthorizationTests::test_trusted_key_cannot_sign_for_another_issuer_even_when_signature_is_valid"),
 ("R05_revoked_key_status","recovery.py","if key.key_status == \"REVOKED\" or key.revoked_at is not None:\n            return FailureCode.RECOVERY_KEY_REVOKED\n        if key.key_status != \"ACTIVE\":\n            return FailureCode.RECOVERY_KEY_DISABLED","if False:\n            return FailureCode.RECOVERY_KEY_REVOKED\n        if False:\n            return FailureCode.RECOVERY_KEY_DISABLED","tests/recovery/test_recovery_state_machine.py::RecoveryKeyRegistryTests::test_issuer_key_unknown_revoked_disabled_purpose_and_duplicate_ids"),
]


def clone_package(dst):
    shutil.copytree(ROOT/"evidence_interface",dst/"evidence_interface")
    shutil.copytree(ROOT/"tests",dst/"tests",ignore=shutil.ignore_patterns("__pycache__",".pytest_cache"))
    (dst/"reports").mkdir()


results=[]
with tempfile.TemporaryDirectory(prefix="v101-mutations-",dir=str(ROOT/"reports")) as temp:
    temp=Path(temp)
    for name,file,old,new,node in PROBES:
        probe=temp/name;probe.mkdir();clone_package(probe)
        targets=[probe/"evidence_interface/sequence.py",probe/"evidence_interface/replay.py"] if file=="MULTI" else [probe/"evidence_interface"/file]
        changed=0
        for source in targets:
            text=source.read_text(encoding="utf-8")
            if old not in text:
                if name=="R04_sequence_progression" and source.name=="replay.py":
                    old2="if envelope.sequence_number != high + 1:"
                    if old2 not in text: continue
                    text=text.replace(old2,"if False and envelope.sequence_number != high + 1:",1);changed+=1
                continue
            text=text.replace(old,new,1);source.write_text(text,encoding="utf-8");changed+=1
            if name.startswith("R04_"):
                # Storage uniqueness and the point-of-consumption check are both part of the rule.
                if source.name=="replay.py" and name=="R04_evidence_id_uniqueness":
                    t=source.read_text();t=t.replace("UNIQUE(stream_id, evidence_id),","",1);source.write_text(t)
                if source.name=="replay.py" and name=="R04_capture_id_uniqueness":
                    t=source.read_text();t=t.replace("UNIQUE(stream_id, capture_id));", ");",1);source.write_text(t)
                if name=="R04_sequence_progression" and source.name=="replay.py":
                    t=source.read_text();t=t.replace("if envelope.sequence_number != high + 1:","if False and envelope.sequence_number != high + 1:",1);source.write_text(t)
        if name=="R05_key_validity_windows":
            source=targets[0];text=source.read_text()
            text=text.replace("if issued < key_from:\n            return FailureCode.RECOVERY_KEY_NOT_YET_VALID","if False and issued < key_from:\n            return FailureCode.RECOVERY_KEY_NOT_YET_VALID",1)
            text=text.replace("if now >= key_until:","if False and now >= key_until:",1)
            text=text.replace("if issued >= key_until:","if False and issued >= key_until:",1)
            source.write_text(text)
        if name.startswith("R04_") and file=="MULTI":
            source=probe/"evidence_interface/replay.py";text=source.read_text()
            if name=="R04_evidence_id_uniqueness":
                text=text.replace('duplicate = conn.execute("SELECT 1 FROM records WHERE stream_id=? AND evidence_id=?", (sid, envelope.evidence_id)).fetchone()\n            if duplicate:', 'duplicate = None\n            if duplicate:',1)
            if name=="R04_capture_id_uniqueness":
                text=text.replace('duplicate = conn.execute("SELECT 1 FROM records WHERE stream_id=? AND capture_id=?", (sid, envelope.capture_id)).fetchone()\n            if duplicate:', 'duplicate = None\n            if duplicate:',1)
            if name=="R04_sequence_progression":
                text=text.replace("if envelope.sequence_number != high + 1:","if False and envelope.sequence_number != high + 1:",1)
            source.write_text(text)
        if name=="R05_revoked_key_status":
            # Also neutralize generic non-ACTIVE rejection so the test proves the revocation gate.
            source=targets[0];text=source.read_text().replace('if key.key_status != "ACTIVE":','if False and key.key_status != "ACTIVE":',1);source.write_text(text)
        cmd=[sys.executable,"-m","pytest","-p","no:cacheprovider","-q",node]
        env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1")
        run=subprocess.run(cmd,cwd=str(probe),env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        detected=changed>0 and run.returncode!=0 and " failed" in run.stdout
        results.append({"mutation":name,"changed_targets":changed,"command":" ".join(cmd),"exit_code":run.returncode,
            "detected":detected,"output":run.stdout})

    # R-06 mutation: a disposable repo copy restores the old direct-write path.
    probe=temp/"R06_historical_direct_write";probe.mkdir()
    stage=probe/"design/evidence-interface-v1.0.1";shutil.copytree(ROOT,stage,ignore=shutil.ignore_patterns("__pycache__",".pytest_cache","v101-mutations-*","APEX-1M-Stage2-Evidence-Interface-v1.0.1.zip"))
    with zipfile.ZipFile(str(REPO/"APEX-1M-Trust-Validation-Harness-v0.1.2.zip")) as z:z.extractall(probe)
    shutil.copy2(REPO/"APEX-1M-Trust-Validation-Harness-v0.1.2.zip",probe/"APEX-1M-Trust-Validation-Harness-v0.1.2.zip")
    # Only the three report/archive files are needed by the isolation check in this disposable repo.
    baseline=stage/"reports/PREIMPLEMENTATION_INVENTORY.json"
    protected=["trust-validation-harness-v0.1.2/reports/internal-exception-probe.json","trust-validation-harness-v0.1.2/reports/CHANGE_MANIFEST.json","APEX-1M-Trust-Validation-Harness-v0.1.2.zip"]
    rows=[]
    import hashlib
    for rel in protected:
        p=probe/rel;rows.append({"path":rel,"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"size_bytes":p.stat().st_size,"classification":"MUTATION_SANDBOX"})
    baseline.write_text(json.dumps({"entries":rows},indent=2),encoding="utf-8")
    tool=stage/"tools/run_historical_isolated.py";text=tool.read_text()
    text=text.replace('with zipfile.ZipFile(str(ZIP)) as zf: zf.extractall(temp_root)\n    tests=temp_root/"trust-validation-harness-v0.1.2"/"tests"', 'tests=REPO/"trust-validation-harness-v0.1.2"/"tests"',1)
    tool.write_text(text)
    cmd=[sys.executable,"-m","pytest","-p","no:cacheprovider","-q",str(stage/"tests/test_isolation/test_historical_harness_isolation.py")]
    run=subprocess.run(cmd,cwd=str(probe),env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1"),text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    results.append({"mutation":"R06_restored_direct_write","changed_targets":1,"command":" ".join(cmd),"exit_code":run.returncode,
        "detected":run.returncode!=0 and " failed" in run.stdout,"output":run.stdout})

# R-1 mutation: restore direct persistence in the public consume() method.
if True:
    probe=temp/"R1_public_consume_direct_write";probe.mkdir(parents=True);clone_package(probe)
    replay=probe/"evidence_interface/replay.py"
    source=replay.read_text(encoding="utf-8")
    vulnerable='''    def consume(self, envelope, *, validated_at):
        """Reject direct persistence; use validate_and_consume_evidence() instead."""
        return ReplayResult(False, FailureCode.INVALID_CONFIGURATION, "")
'''
    restored='''    def consume(self, envelope, *, validated_at):
        """MUTATION: restore the historical direct-write behavior."""
        return self._persist_validated(envelope, validated_at=validated_at)
'''
    if vulnerable not in source:
        raise SystemExit("R-1 mutation target not found; refusing to report a skipped mutation")
    replay.write_text(source.replace(vulnerable,restored,1),encoding="utf-8")
    cmd=[sys.executable,"-m","pytest","-p","no:cacheprovider","-q",
         "tests/recovery/test_replay_store.py::ReplayStoreTests::test_public_consume_fails_closed_without_persisting"]
    run=subprocess.run(cmd,cwd=str(probe),env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1"),
        text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    results.append({"mutation":"R1_public_consume_direct_write","changed_targets":1,
        "command":" ".join(cmd),"exit_code":run.returncode,
        "detected":run.returncode!=0 and " failed" in run.stdout,"output":run.stdout})

output={"mutation_count":len(results),"detected_count":sum(bool(x["detected"]) for x in results),"all_detected":bool(results) and all(x["detected"] for x in results),"results":results}
report_path=Path(os.environ.get("APEX_MUTATION_REPORT_PATH", str(ROOT/"reports/MUTATION_RESULTS.json")))
report_path.parent.mkdir(parents=True, exist_ok=True)
report_path.write_text(json.dumps(output,indent=2,sort_keys=True)+"\n",encoding="utf-8")
print("Detected %d/%d targeted mutations"%(output["detected_count"],output["mutation_count"]))
for row in results: print("%s: %s (exit %d)"%(row["mutation"],"DETECTED" if row["detected"] else "MISSED",row["exit_code"]))
sys.exit(not output["all_detected"])
