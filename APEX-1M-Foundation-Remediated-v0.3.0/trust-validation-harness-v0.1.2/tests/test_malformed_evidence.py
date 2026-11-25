"""TVH-123: malformed structured evidence has deterministic rejection; errors stay errors."""
from dataclasses import replace
from decimal import Decimal
import json, subprocess, sys, xml.etree.ElementTree as ET
from pathlib import Path
import pytest
from harness import synthetic_factory as f
from harness.completeness import validate_completeness
from harness.costs import validate_costs
from harness.freshness import validate_freshness
from harness.models import Outcome, PnlComponent

A="SYNTH_ACCOUNT_001"; S="SYNTH_SERVER_001"
def account_freshness(snapshot):
    return validate_freshness(snapshot,f.NOW,expected_account=A,expected_server=S,max_age_seconds=60,expected_stream="account")
def completeness(record,stream="orders"):
    return validate_completeness(record,expected_account=A,expected_server=S,expected_stream=stream)

def test_C01_mixed_page_sequence_types_rejected():
    rec=f.complete_record("orders",pages=2); pages=(rec.pages[0],replace(rec.pages[1],sequence="2"))
    rec=replace(rec,pages=pages,payload_hash=""); rec=replace(rec,payload_hash=__import__("harness.integrity",fromlist=["digest"]).digest(rec))
    d=completeness(rec)
    assert d.outcome is Outcome.REJECT_INVALID_SEQUENCE and not d.accepted

def test_C02_missing_account_timestamp_rejected():
    d=account_freshness(replace(f.account(),timestamp=None))
    assert d.outcome is Outcome.REJECT_INVALID_TIMESTAMP and not d.accepted

def test_C03_missing_page_timestamp_rejected():
    rec=f.complete_record("orders"); rec=replace(rec,pages=(replace(rec.pages[0],covered_end=None),),payload_hash="")
    d=completeness(rec)
    assert d.outcome is Outcome.REJECT_INVALID_TIMESTAMP and not d.accepted

def test_C04_null_timestamp_rejected():
    d=account_freshness(replace(f.account(),timestamp=None))
    assert d.outcome is Outcome.REJECT_INVALID_TIMESTAMP and not d.accepted

def test_C05_invalid_timestamp_type_rejected():
    d=account_freshness(replace(f.account(),timestamp="not-a-datetime"))
    assert d.outcome is Outcome.REJECT_INVALID_TIMESTAMP and not d.accepted

def test_C06_missing_account_id_rejected():
    d=account_freshness(replace(f.account(),account_id=""))
    assert d.outcome is Outcome.REJECT_MISSING_FIELD and not d.accepted

def test_C07_invalid_sequence_type_rejected():
    d=account_freshness(replace(f.account(),sequence="1"))
    assert d.outcome is Outcome.REJECT_INVALID_SEQUENCE and not d.accepted

def test_C08_missing_sequence_rejected():
    d=account_freshness(replace(f.account(),sequence=None))
    assert d.outcome is Outcome.REJECT_INVALID_SEQUENCE and not d.accepted

def test_C09_invalid_page_count_rejected():
    rec=replace(f.complete_record("orders"),expected_pages="1",payload_hash="")
    d=completeness(rec)
    assert d.outcome is Outcome.REJECT_INVALID_COMPLETENESS and not d.accepted

def test_C10_non_decimal_cost_rejected():
    c=PnlComponent("SYNTH_COST_1","commission","1","USD","SYNTH_DEAL_1","SYNTH_POS_1")
    d,_=validate_costs((c,),"USD",f.NOW)
    assert d.outcome is Outcome.REJECT_INVALID_DECIMAL and not d.accepted

@pytest.mark.parametrize("value",[Decimal("NaN")],ids=["C11_NaN"])
def test_C11_nan_rejected(value):
    c=PnlComponent("SYNTH_COST_NAN","commission",value,"USD","SYNTH_DEAL_1","SYNTH_POS_1")
    d,_=validate_costs((c,),"USD",f.NOW)
    assert d.outcome is Outcome.REJECT_INVALID_DECIMAL and not d.accepted

@pytest.mark.parametrize("value",[Decimal("Infinity"),Decimal("-Infinity")],ids=["positive-infinity","negative-infinity"])
def test_C12_infinity_rejected(value):
    c=PnlComponent("SYNTH_COST_INF","commission",value,"USD","SYNTH_DEAL_1","SYNTH_POS_1")
    d,_=validate_costs((c,),"USD",f.NOW)
    assert d.outcome is Outcome.REJECT_INVALID_DECIMAL and not d.accepted

def test_C13_non_record_completeness_is_deterministic():
    d=validate_completeness(None,expected_account=A,expected_server=S,expected_stream="orders")
    assert d.outcome is Outcome.REJECT_MALFORMED_EVIDENCE and not d.accepted

@pytest.mark.parametrize("case",["bad_sequence","bad_stream","bad_page"],ids=["C14_sequence","C14_stream","C14_page"])
def test_C14_malformed_required_evidence_never_accepts(case):
    rec=f.complete_record("orders")
    if case=="bad_sequence": rec=replace(rec,pages=(replace(rec.pages[0],sequence=[]),),payload_hash="")
    elif case=="bad_stream": rec=replace(rec,stream=[],payload_hash="")
    else: rec=replace(rec,pages=(None,),payload_hash="")
    d=completeness(rec)
    assert not d.accepted and d.outcome is not Outcome.ACCEPT_FOR_SYNTHETIC_TEST


def test_C15_injected_internal_exception_is_reported_as_error_not_pass(tmp_path):
    sample=tmp_path/"test_injected_internal_error.py"
    sample.write_text('import pytest\n@pytest.fixture(autouse=True)\ndef broken_setup():\n    raise RuntimeError("synthetic injected internal fault")\ndef test_security_probe():\n    assert True\n',encoding="utf-8")
    report=tmp_path/"internal-error.xml"
    cmd=[sys.executable,"-m","pytest","-p","no:cacheprovider",f"--junitxml={report}",str(sample),"-q"]
    run=subprocess.run(cmd,text=True,capture_output=True,timeout=30)
    root=ET.parse(report).getroot(); suites=[root] if root.tag=="testsuite" else list(root.iter("testsuite"))
    counts={k:sum(int(s.attrib.get(k,"0")) for s in suites) for k in ("tests","failures","errors","skipped")}
    tc=next(root.iter("testcase")); err=tc.find("error")
    assert run.returncode!=0
    assert counts=={"tests":1,"failures":0,"errors":1,"skipped":0}
    assert err is not None and "RuntimeError" in err.attrib.get("message","")
    package=Path(__file__).resolve().parents[1]
    (package/"reports"/"internal-exception-probe.json").write_text(json.dumps({
        "scenario_id":"C15","command":cmd,"exit_code":run.returncode,
        "counts":counts,"exception_type":"RuntimeError","runner_status":"ERROR_NOT_PASS",
        "unexpected_exception_reported":err.attrib.get("message","")
    },indent=2,sort_keys=True)+"\n",encoding="utf-8")
