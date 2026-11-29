#!/usr/bin/env python3
"""OBSOLETE HISTORICAL PROBE — NOT CURRENT TESTS.

This developer-only script reproduces vulnerabilities in the frozen v1.0.0
baseline. Its embedded R04 probes intentionally assert the old direct-write
ReplayStore.consume() behavior. Do not use these expectations for current code,
do not run this as a pytest module, and do not package it as a runtime component.
Use the v1.0.1 regression suite and tools/mutation_checks.py for current checks.
"""
__test__ = False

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
SOURCE=REPO/"design/evidence-interface-v1.0.0"
V012=REPO/"APEX-1M-Trust-Validation-Harness-v0.1.2.zip"
OUT=ROOT/"reports/BASELINE_REPRODUCTIONS.json"
probe='''
import base64, hashlib, json, subprocess, sys, tempfile, zipfile
from datetime import datetime, timezone
from pathlib import Path
from evidence_interface.enums import EvidenceClass, RecoveryState
from evidence_interface.recovery import RecoveryController, RecoveryPermit, _PERMIT_TOKEN, verify_recovery_authorization
from evidence_interface.models import TrustedKey
from evidence_interface.policy import reference_policy
from evidence_interface.schema import parse_envelope
from evidence_interface.validation import validate_evidence
from evidence_interface.replay import ReplayStore
from tests.support import NOW, expected, initial_prior, make_mapping, registry, seal, MemoryAnchor, synthetic_ready
from tests.recovery.test_replay_store import envelope

def test_R01_token_allows_forged_persisted_recovery_transition(tmp_path):
    db=tmp_path/"r.sqlite"; cp=tmp_path/"r.json"; anchor=MemoryAnchor()
    store=ReplayStore.initialize_synthetic_test_store(db,cp,anchor=anchor)
    assert store.transition_recovery(RecoveryState.RECOVERY_REQUIRED) is None
    assert store.transition_recovery(RecoveryState.RECOVERY_IN_PROGRESS) is None
    fake=RecoveryPermit("attacker-transition",store._database_digest(),0,"attacker","SYNTHETIC_TEST_ONLY",_PERMIT_TOKEN)
    assert store.transition_recovery(RecoveryState.RECOVERY_VERIFIED,permit=fake) is None
    assert ReplayStore(db,cp,anchor=anchor).recovery_state()==RecoveryState.RECOVERY_VERIFIED

def test_R02_zero_volume_is_accepted_by_original_validator():
    m=make_mapping("position_snapshot");m["payload"]["positions"][0]["volume"]="0"
    raw=seal(m);_,_,trust=__import__("tests.support",fromlist=["create_test_keys"]).create_test_keys()
    r=validate_evidence(raw,expected_identity=expected("position_snapshot"),policy_registry=registry(),
      policy_version="offline-synthetic-v1",prior_state=initial_prior("position_snapshot"),trust_material=trust,now=NOW)
    assert r.accepted

def test_R03_two_year_old_broker_date_passes_with_fresh_capture():
    m=make_mapping();m["broker_trade_date"]="2024-01-05"
    raw=seal(m);_,_,trust=__import__("tests.support",fromlist=["create_test_keys"]).create_test_keys()
    r=validate_evidence(raw,expected_identity=expected(),policy_registry=registry(),
      policy_version="offline-synthetic-v1",prior_state=initial_prior(),trust_material=trust,now=NOW)
    assert r.accepted

def test_R04_new_capture_with_unchanged_payload_is_rejected_as_replay(tmp_path):
    db=tmp_path/"r.sqlite";cp=tmp_path/"r.json";anchor=MemoryAnchor()
    store=synthetic_ready(ReplayStore.initialize_synthetic_test_store(db,cp,anchor=anchor))
    first=envelope(1);second=envelope(2,same_payload=True)
    assert store.consume(first,validated_at="2026-01-05T12:00:00.000000Z").accepted
    result=store.consume(second,validated_at="2026-01-05T12:00:01.000000Z")
    assert not result.accepted and result.failure.value=="REPLAY_DETECTED"

def test_R05_untrusted_issuer_and_no_validity_window_are_accepted():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from evidence_interface.canonicalization import canonical_json
    private=Ed25519PrivateKey.generate();public=private.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)
    key=TrustedKey("key-1","Ed25519",public,"OWNER_APPROVED_RECOVERY","ACTIVE","2030-01-01T00:00:00.000000Z","2031-01-01T00:00:00.000000Z","trusted-issuer")
    body={"transition_id":"t-1","database_sha256":"a"*64,"high_watermark":0,"issuer_id":"attacker-issuer","target_state":"RECOVERY_VERIFIED"}
    permit=verify_recovery_authorization(transition_id=body["transition_id"],database_sha256=body["database_sha256"],high_watermark=0,
      issuer_id=body["issuer_id"],key_id=key.key_id,signature_b64=base64.b64encode(private.sign(canonical_json(body))).decode(),trusted_keys=(key,))
    assert permit is not None and permit.issuer_id=="attacker-issuer"

def test_R06_historical_report_write_is_reproduced_only_in_disposable_copy(tmp_path):
    import os
    source=Path(os.environ["APEX_V012_ZIP"])
    with zipfile.ZipFile(source) as z: z.extractall(tmp_path)
    package=tmp_path/"trust-validation-harness-v0.1.2"
    report=package/"reports/internal-exception-probe.json"
    before=hashlib.sha256(report.read_bytes()).hexdigest()
    cmd=[sys.executable,"-m","pytest","-p","no:cacheprovider","-q",str(package/"tests")]
    run=subprocess.run(cmd,cwd=tmp_path,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    after=hashlib.sha256(report.read_bytes()).hexdigest()
    assert run.returncode==0 and before!=after and "90 passed" in run.stdout
'''

env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1",APEX_V012_ZIP=str(V012))
with tempfile.TemporaryDirectory(prefix="v100-baseline-",dir=str(ROOT/"reports")) as td:
    sandbox=Path(td); package=sandbox/"v1.0.0"; shutil.copytree(SOURCE,package,ignore=shutil.ignore_patterns("APEX-1M-Stage2-Evidence-Interface-v1.0.0.zip","__pycache__",".pytest_cache"))
    full=[sys.executable,"-m","pytest","-p","no:cacheprovider","-q",str(package/"tests")]
    baseline=subprocess.run(full,cwd=sandbox,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    (package/"tests/test_v100_defect_probes.py").write_text(probe,encoding="utf-8")
    exploit=[sys.executable,"-m","pytest","-p","no:cacheprovider","-q",str(package/"tests/test_v100_defect_probes.py")]
    reproduction=subprocess.run(exploit,cwd=sandbox,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    result={"v1_0_0_source_sha256":__import__("hashlib").sha256((SOURCE/"reports/FILE_MANIFEST.json").read_bytes()).hexdigest(),
      "full_suite":{"command":" ".join(full),"exit_code":baseline.returncode,"output":baseline.stdout},
      "finding_reproductions":{"command":" ".join(exploit),"exit_code":reproduction.returncode,"output":reproduction.stdout,
        "R-01": "reproduced" if "test_R01" in probe and reproduction.returncode==0 else "not reproduced",
        "R-02": "reproduced" if reproduction.returncode==0 else "not reproduced",
        "R-03": "reproduced" if reproduction.returncode==0 else "not reproduced",
        "R-04": "reproduced" if reproduction.returncode==0 else "not reproduced",
        "R-05": "reproduced" if reproduction.returncode==0 else "not reproduced",
        "R-06": "reproduced" if reproduction.returncode==0 else "not reproduced"}}
OUT.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")
print(json.dumps(result,indent=2))
sys.exit(0 if baseline.returncode==0 and reproduction.returncode==0 else 1)
