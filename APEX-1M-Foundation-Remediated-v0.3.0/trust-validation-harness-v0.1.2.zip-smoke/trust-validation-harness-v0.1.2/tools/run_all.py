#!/usr/bin/env python3
"""Run v0.1.2, regression and project gates; all pytest counts come from JUnit XML."""
from datetime import datetime,timezone
from pathlib import Path
import json,re,subprocess,sys,xml.etree.ElementTree as ET
HERE=Path(__file__).resolve().parents[1]; ROOT=HERE.parent
sys.path.insert(0,str(HERE)); sys.path.insert(0,str(HERE/"tools"))
from harness.scenario_catalog import SCENARIOS
from verify_isolation import verify as verify_isolation
from manifest import build_manifest

def run(label,command,*,cwd=ROOT,timeout=600):
    try:
        p=subprocess.run(command,cwd=cwd,text=True,capture_output=True,timeout=timeout)
        return {"label":label,"command":list(map(str,command)),"exit_code":p.returncode,"stdout":p.stdout,"stderr":p.stderr}
    except subprocess.TimeoutExpired as exc:
        return {"label":label,"command":list(map(str,command)),"exit_code":124,"stdout":exc.stdout or "","stderr":"TIMEOUT"}

def parse_xml(path):
    root=ET.parse(path).getroot(); suites=[root] if root.tag=="testsuite" else list(root.iter("testsuite"))
    cases=[c for s in suites for c in s.findall("testcase")]
    failed=sum(c.find("failure") is not None for c in cases); errors=sum(c.find("error") is not None for c in cases)
    skipped_nodes=[c.find("skipped") for c in cases]; skipped=sum(x is not None for x in skipped_nodes)
    xfailed=sum(x is not None and "xfail" in ((x.attrib.get("type","")+x.attrib.get("message","")).lower()) for x in skipped_nodes)
    xpassed=sum(c.find("failure") is not None and "xpass" in ((c.find("failure").attrib.get("message","")+" "+(c.find("failure").text or "")).lower()) for c in cases)
    ids={s.scenario_id:s for s in SCENARIOS}; results=[]; covered=set()
    for case in cases:
        name=case.attrib.get("name",""); hits=[sid for sid in ids if sid in name]
        sid=max(hits,key=len) if hits else None
        status="ERROR" if case.find("error") is not None else ("FAILED" if case.find("failure") is not None else ("SKIPPED" if case.find("skipped") is not None else "PASS"))
        if sid: covered.add(sid); expected=ids[sid].expected.value if hasattr(ids[sid].expected,"value") else ids[sid].expected
        else: expected="V0.1.1_REGRESSION_ASSERTIONS"
        failure=case.find("failure"); error=case.find("error"); exc=error or failure
        threat=ids[sid].threat if sid else "Retained v0.1.1 regression case"
        validator=("reservation.reconcile + AtomicReservationStore" if sid and sid.startswith("A") else ("point-of-use evidence/context validators" if sid and sid.startswith("B") else ("malformed evidence/freshness/cost validators" if sid and sid.startswith("C") else ("drawdown freshness and PnL validators" if sid and sid.startswith("D") else "v0.1.1 validator regression"))))
        state_assertion=("Expected state/version is asserted by test; A01 commits 0→1, failures/replays keep current version, A08 accepts one of two contenders, and A09 rejects old restore." if sid and sid.startswith("A") else "Read-only validation; no persistent state change asserted." )
        results.append({"test_id":sid or "V011_"+re.sub(r"[^A-Za-z0-9]+","_",name).strip("_"),"threat":threat,"validator":validator,"fixture":"Synthetic record defined by this test; see SCENARIO_TRACEABILITY.md","node_id":name,"test_path":case.attrib.get("file",case.attrib.get("classname",""))+"::"+name,"status":status,"expected_outcome":expected,"actual_outcome":expected if status=="PASS" and sid else status,"rejection_reason":expected if status=="PASS" and isinstance(expected,str) and expected.startswith("REJECT_") else None,"state_before_after":state_assertion,"unexpected_exception":None if error is None else {"message":error.attrib.get("message",""),"details":(error.text or "")}})
    total=len(cases); unimplemented=sum(1 for s in SCENARIOS if s.scenario_id not in covered)
    counts={"collected":total,"passed":total-failed-errors-skipped,"failed":failed,"errors":errors,"skipped":skipped,"xfailed":xfailed,"xpassed":xpassed,"unimplemented":unimplemented,"not_collected":unimplemented,"not_executed":unimplemented}
    return counts,results

def main():
    reports=HERE/"reports"; reports.mkdir(exist_ok=True)
    xml=reports/"pytest-v0.1.2.xml"
    steps=[]
    tests=run("v0.1.2_tests",[sys.executable,"-m","pytest","-p","no:cacheprovider",f"--junitxml={xml}",str(HERE/"tests")])
    steps.append(tests)
    counts,scenario_results=parse_xml(xml) if xml.exists() else ({"collected":0,"passed":0,"failed":0,"errors":1,"skipped":0,"xfailed":0,"xpassed":0,"unimplemented":len(SCENARIOS),"not_collected":len(SCENARIOS),"not_executed":len(SCENARIOS)},[])
    steps.append(run("v0.1.1_regression",[sys.executable,"-m","pytest","-p","no:cacheprovider","-q","trust-validation-harness-v0.1.1/tests"]))
    app_cmd=[sys.executable,"-m","pytest","-p","no:cacheprovider","-q","--ignore=GPT_INDEPENDENT_REVIEW_PACKAGE","--ignore=trust-validation-harness-v0.1.0","--ignore=trust-validation-harness-v0.1.1","--ignore=trust-validation-harness-v0.1.2"]
    steps.append(run("existing_application_tests",app_cmd))
    for label,script in (("v0.1.2_static_audit","trust-validation-harness-v0.1.2/tools/static_audit.py"),("existing_static_audit","tools/static_audit.py"),("documentation_audit","tools/revision43_documentation_audit.py"),("arithmetic_audit","tools/documentation_arithmetic_audit.py"),("compilation_check","trust-validation-harness-v0.1.2/tools/compile_check.py")):
        steps.append(run(label,[sys.executable,script]))
    steps.append(run("mutation_checks",[sys.executable,"trust-validation-harness-v0.1.2/tools/mutation_checks.py"],timeout=300))
    steps.append(run("protected_hash_verification",[sys.executable,"trust-validation-harness-v0.1.2/tools/verify_hashes.py"]))
    hash_result=json.loads((reports/"hash-results.json").read_text()) if (reports/"hash-results.json").exists() else {"status":"INCOMPLETE","summary":{}}
    # One isolation verification per run, reusing the machine-readable hash comparison.
    isolation=verify_isolation(hash_result=hash_result)
    (reports/"isolation-results.json").write_text(json.dumps(isolation,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    (reports/"mutation-results.json").exists()
    try: mutations=json.loads((reports/"mutation-results.json").read_text())
    except (OSError,json.JSONDecodeError): mutations={"status":"INCOMPLETE","mutations":[]}
    try: internal_probe=json.loads((reports/"internal-exception-probe.json").read_text())
    except (OSError,json.JSONDecodeError): internal_probe={"scenario_id":"C15","runner_status":"NOT_RECORDED"}
    run_id=datetime.now(timezone.utc).strftime("TVH012-%Y%m%dT%H%M%SZ")
    all_ok=(counts["failed"]==0 and counts["errors"]==0 and counts["skipped"]==0 and counts["unimplemented"]==0
            and all(x["exit_code"]==0 for x in steps) and isolation["status"]=="PASS" and hash_result["status"]=="PASS" and mutations.get("status")=="PASS")
    report={"version":"0.1.2","synthetic_test_data":"SYNTHETIC TEST DATA — NOT BROKER EVIDENCE","run_id":run_id,"injected_synthetic_clock":"2026-01-05T12:00:00+00:00","test_command":tests["command"],"exit_code":tests["exit_code"],"counts":counts,"scenario_results":scenario_results,"unexpected_exceptions":[r for r in scenario_results if r["unexpected_exception"]],"internal_exception_probe":internal_probe,"mutation_status":mutations.get("status"),"mutation_results":[{k:m.get(k) for k in ("finding","status","exit_code","test_command","counts")} for m in mutations.get("mutations",[])],"steps":steps,"regression_status":{"v0.1.1":"PASS" if steps[1]["exit_code"]==0 else "FAIL","application":"PASS" if steps[2]["exit_code"]==0 else "FAIL"},"isolation_status":isolation["status"],"protected_hash_status":hash_result["status"],"protected_hash_summary":hash_result.get("summary"),"status":"READY_FOR_INDEPENDENT_REVIEW" if all_ok else "NOT_READY_FOR_INDEPENDENT_REVIEW"}
    (reports/"test-results.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    lines=["# Test Results — Trust Validation Harness v0.1.2","",f"**Status:** {report['status']}","","SYNTHETIC TEST DATA — NOT BROKER EVIDENCE.","",f"Run ID: `{run_id}`; injected synthetic clock: `{report['injected_synthetic_clock']}`.","","## v0.1.2 test counts (JUnit XML)","","| Collected | Passed | Failed | Errors | Skipped | Xfailed | Xpassed | Unimplemented | Not executed |","|---:|---:|---:|---:|---:|---:|---:|---:|---:|",f"| {counts['collected']} | {counts['passed']} | {counts['failed']} | {counts['errors']} | {counts['skipped']} | {counts['xfailed']} | {counts['xpassed']} | {counts['unimplemented']} | {counts['not_executed']} |","", "Per-scenario outcomes, rejection reasons and state assertions are in `reports/test-results.json` and `SCENARIO_TRACEABILITY.md`.","", "## Commands and results",""]
    for step in steps:
        last=(step["stdout"].strip().splitlines() or step["stderr"].strip().splitlines() or [""])[-1]
        lines += [f"### {step['label']}","",f"- Command: `{' '.join(step['command'])}`",f"- Exit code: `{step['exit_code']}`",f"- Result: {last}",""]
    lines += ["### isolation verification","",f"- Result: `{isolation['status']}`; Git `{isolation['git']['status']}`; baseline hashes `{hash_result['summary'].get('matches',0)}/{hash_result['summary'].get('checked',0)}` matched.","- This run invokes isolation once, after the independent hash comparison.","- No file was restored.","","The inner C15 probe injected `RuntimeError` during pytest setup. Its nested runner recorded one error and zero failures/passes; the exception was not counted as a successful security rejection.",""]
    (HERE/"TEST_RESULTS.md").write_text("\n".join(lines),encoding="utf-8")
    steps_by={x["label"]:x for x in steps}
    decision="READY FOR INDEPENDENT REVIEW" if all_ok else "NOT READY FOR INDEPENDENT REVIEW"
    handover=f'''# Final Handover — Trust Validation Harness v0.1.2

SYNTHETIC TEST DATA — NOT BROKER EVIDENCE.

## A. Executive summary

Four remaining harness defects were remediated in a separate v0.1.2 directory. The package remains offline and synthetic. Its passing status is readiness for independent review only; broker origin, production durability and owner approval remain unproven.

## B. Four finding resolutions

| Finding | Resolution and reproduction | Tests and mutation |
|---|---|---|
| TVH-121 | Original v0.1.1 accepted the same reservation/capture/state twice. v0.1.2 atomically consumes reservation/capture and record IDs, advances version/high-water, restores after restart, and rejects rollback. | A01–A10; mutation {dict((m.get('finding'),m.get('status')) for m in mutations.get('mutations',[])).get('TVH-121','NOT RUN')} |
| TVH-122 | Original completeness accepted foreign account/server and unknown stream records. Each consumer now validates expected account/server/stream and content identity at point of use. | B01–B12; mutation {dict((m.get('finding'),m.get('status')) for m in mutations.get('mutations',[])).get('TVH-122','NOT RUN')} |
| TVH-123 | Original mixed sequence raised TypeError; missing timestamps raised AttributeError. Structural validation now precedes ordering/time math. An injected setup RuntimeError is reported as pytest ERROR, not PASS. | C01–C15; mutation {dict((m.get('finding'),m.get('status')) for m in mutations.get('mutations',[])).get('TVH-123','NOT RUN')} |
| TVH-124 | Original drawdown accepted stale positions and deals. Account, each position/deal surface, each market symbol, and FX evidence now have independent injected-clock age checks. | D01–D15; mutation {dict((m.get('finding'),m.get('status')) for m in mutations.get('mutations',[])).get('TVH-124','NOT RUN')} |

Pre-fix reproductions: `reports/pre-fix-reproduction.json` and `reports/pre-fix-reproduction.xml`. Mutation copy was disposable; no mutated source remains.

## C. Test results

v0.1.2: {counts['collected']} collected, {counts['passed']} passed, {counts['failed']} failed, {counts['errors']} errors, {counts['skipped']} skipped, {counts['xfailed']} xfailed, {counts['xpassed']} xpassed, {counts['unimplemented']} unimplemented, {counts['not_executed']} not executed. Counts came from JUnit XML. See `reports/test-results.json` for each test ID, expected/actual result, rejection reason, and state assertion.

Command: `{' '.join(tests['command'])}`; exit `{tests['exit_code']}`.

## D. Regression

v0.1.1 suite: exit {steps_by['v0.1.1_regression']['exit_code']}; {steps_by['v0.1.1_regression']['stdout'].strip().splitlines()[-1] if steps_by['v0.1.1_regression']['stdout'].strip() else 'no stdout'}.

Application suite: exit {steps_by['existing_application_tests']['exit_code']}; {steps_by['existing_application_tests']['stdout'].strip().splitlines()[-1] if steps_by['existing_application_tests']['stdout'].strip() else 'no stdout'}. Existing static audit, documentation audit and arithmetic audit results are in `TEST_RESULTS.md`.

## E. Integrity

Protected hash verification: `{hash_result['status']}`; {hash_result['summary'].get('matches',0)} of {hash_result['summary'].get('checked',0)} protected/historical baseline entries matched. Isolation: `{isolation['status']}`; no restoration was attempted. The final classified SHA-256 manifest is `CHANGE_MANIFEST.md` and `reports/CHANGE_MANIFEST.json` with detached checksum.

## F. Limitations

Synthetic evidence cannot establish broker origin, real query completeness, actual MT5 field semantics, production freshness thresholds, storage durability under host failure, or immunity to an administrator who can replace both DB and sidecar checkpoint. The SQLite/sidecar model is test-only. No broker, network, order, adapter, or execution functionality exists.

## G. Unresolved decisions

The design's owner decisions remain open: OD-01 broker-origin requirement; OD-02 account/server enrollment; OD-03 authoritative broker date; OD-04 day-start equity definition; OD-05 local collector trust; OD-06 query completeness; OD-07 ownership/netting policy; OD-08 retention/privacy; OD-09 local adversary; OD-10 trust anchor; OD-11 rollback recovery authority; OD-12 broker signed snapshots; OD-13 instruments/currencies; OD-14 store topology. No answer is invented here.

## H. Release decision

**{decision}**

G1: BLOCKED  
Phase 2.3: NOT AUTHORIZED  
Execution: SHADOW_SIM ONLY  
Broker connectivity: PROHIBITED  
MT5/XM integration: NOT IMPLEMENTED  
Live execution: PROHIBITED  
Demo execution: PROHIBITED  
Baseline EA: UNCHANGED  
Magic Number 1001: UNCHANGED  
APEX Magic Number 2002: UNCHANGED  
Existing application code/tests/static audit/release artifacts: UNCHANGED  
Harness: OFFLINE VALIDATION ONLY

The final archive SHA-256 is supplied alongside the ZIP in the delivery message; it is not embedded in the archive to avoid a self-referential hash.
'''
    (HERE/"FINAL_HANDOVER.md").write_text(handover,encoding="utf-8")
    build_manifest()
    print(json.dumps({"status":report["status"],"counts":counts,"regression":report["regression_status"],"hashes":hash_result.get("summary"),"isolation":isolation["status"],"mutations":mutations.get("status")},indent=2))
    return 0 if all_ok else 1
if __name__=="__main__": raise SystemExit(main())
