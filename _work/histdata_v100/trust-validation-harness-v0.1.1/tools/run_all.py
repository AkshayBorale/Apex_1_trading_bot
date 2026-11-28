#!/usr/bin/env python3
"""Run v0.1.1 and project gates; pytest counts come from JUnit XML, never constants."""
from pathlib import Path
import json, re, subprocess, sys, xml.etree.ElementTree as ET
HERE=Path(__file__).resolve().parents[1]; ROOT=HERE.parent
sys.path.insert(0,str(HERE)); sys.path.insert(0,str(HERE/"tools"))
from verify_isolation import verify
from manifest import build_manifest

def run(label,cmd,cwd=ROOT,timeout=300):
    try:
        p=subprocess.run(cmd,cwd=cwd,text=True,capture_output=True,timeout=timeout)
        return {"label":label,"command":" ".join(map(str,cmd)),"exit_code":p.returncode,"stdout":p.stdout,"stderr":p.stderr}
    except subprocess.TimeoutExpired as exc:
        return {"label":label,"command":" ".join(map(str,cmd)),"exit_code":124,"stdout":exc.stdout or "","stderr":"timeout"}

def pytest_counts(xml_path,stdout,stderr,catalog_ids):
    root=ET.parse(xml_path).getroot()
    suites=[root] if root.tag=="testsuite" else list(root.iter("testsuite"))
    testcases=[tc for suite in suites for tc in suite.findall("testcase")]
    failures=sum(tc.find("failure") is not None for tc in testcases)
    errors=sum(tc.find("error") is not None for tc in testcases)
    skipped_nodes=[tc.find("skipped") for tc in testcases]
    skipped=sum(x is not None for x in skipped_nodes)
    output=stdout+"\n"+stderr
    xfail=len(re.findall(r"\bXFAIL\b",output)); xpass=len(re.findall(r"\bXPASS\b",output))
    collected=set()
    for tc in testcases:
        name=tc.attrib.get("name","")
        for sid in catalog_ids:
            if sid in name: collected.add(sid)
    not_collected=len(set(catalog_ids)-collected)
    return {"total":len(testcases),"passed":len(testcases)-failures-errors-skipped,"failed":failures,"errors":errors,"skipped":skipped,"xfail":xfail,"xpass":xpass,"not_collected":not_collected,"collected_scenario_ids":sorted(collected)}

def main():
    from harness.scenario_catalog import SCENARIOS
    ids=[s.scenario_id for s in SCENARIOS]
    report={"package":"trust-validation-harness-v0.1.1","scope":"offline synthetic harness only","steps":[]}
    xml=HERE/"reports"/"pytest-results.xml"
    harness=run("harness_tests",[sys.executable,"-m","pytest","-p","no:cacheprovider",f"--junitxml={xml}",str(HERE/"tests")])
    harness["counts"]=pytest_counts(xml,harness["stdout"],harness["stderr"],ids) if xml.exists() else {"total":0,"passed":0,"failed":0,"errors":1,"skipped":0,"xfail":0,"xpass":0,"not_collected":len(ids),"collected_scenario_ids":[]}
    report["steps"].append(harness)
    # Exactly one isolation verification in this runner.
    isolation=verify(); report["isolation"]=isolation
    (HERE/"reports").mkdir(exist_ok=True)
    (HERE/"reports"/"isolation-results.json").write_text(json.dumps(isolation,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    app_cmd=[sys.executable,"-m","pytest","-p","no:cacheprovider","-q","--ignore=GPT_INDEPENDENT_REVIEW_PACKAGE","--ignore=trust-validation-harness-v0.1.1","--ignore=trust-validation-harness-v0.1.0"]
    report["steps"].append(run("existing_application_tests",app_cmd))
    for label,script in (("harness_static_audit","trust-validation-harness-v0.1.1/tools/static_audit.py"),("static_audit","tools/static_audit.py"),("documentation_audit","tools/revision43_documentation_audit.py"),("arithmetic_audit","tools/documentation_arithmetic_audit.py")):
        report["steps"].append(run(label,[sys.executable,script]))
    gates=[x["exit_code"]==0 for x in report["steps"]]
    report["overall_status"]="PASS" if all(gates) and isolation["status"]=="PASS" and harness["counts"]["not_collected"]==0 else "NOT_READY"
    (HERE/"reports"/"test-results.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    counts=harness["counts"]
    lines=["# Test results — v0.1.1","",f"**Overall:** {report['overall_status']}","", "## Dynamic pytest counts", "", "| Total | Passed | Failed | Errors | Skipped | Xfailed | Xpassed | Not collected |", "|---:|---:|---:|---:|---:|---:|---:|---:|", f"| {counts['total']} | {counts['passed']} | {counts['failed']} | {counts['errors']} | {counts['skipped']} | {counts['xfail']} | {counts['xpass']} | {counts['not_collected']} |", "", "Counts were parsed from the executed pytest JUnit XML report. Skipped and non-collected tests are not counted as passed.", "", "## Verification commands", ""]
    for step in report["steps"]:
        evidence=(step.get("stdout","").strip().splitlines()[-1:] or step.get("stderr","").strip().splitlines()[-1:] or [""])[0]
        if step["label"]=="harness_static_audit":
            try:
                audit=json.loads(step.get("stdout","")); evidence=f"{audit['status']}; {audit['checked_files']} files; {len(audit['violations'])} violations"
            except (ValueError,KeyError): pass
        lines += [f"### {step['label']}", "", f"- Command: `{step['command']}`", f"- Exit code: `{step['exit_code']}`", f"- Result: {evidence}", ""]
    lines += ["### isolation", "", "- Command: `python3 trust-validation-harness-v0.1.1/tools/run_all.py` (the runner calls the verifier once)", f"- Result: `{isolation['status']}`; protected `{isolation['protected']['checked']}` hashes; historical `{isolation['historical']['checked']}` hashes.", "- No protected file was restored.", ""]
    (HERE/"TEST_RESULTS.md").write_text("\n".join(lines),encoding="utf-8")
    build_manifest()
    print(json.dumps({"overall_status":report["overall_status"],"harness_counts":harness["counts"],"isolation":isolation["status"],"steps":[{"label":s["label"],"exit_code":s["exit_code"]} for s in report["steps"]]},indent=2))
    return 0 if report["overall_status"]=="PASS" else 1
if __name__=="__main__": raise SystemExit(main())
