#!/usr/bin/env python3
"""Run requested v1.0.1 test groups and write JUnit-backed counts."""
import json, os, subprocess, sys, time, xml.etree.ElementTree as ET
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; REPORTS=ROOT/"reports"
GROUPS={"all":"tests","recovery":"tests/recovery","volume":"tests/volume","broker_date":"tests/broker_date","replay":"tests/replay_v101","key_registry":"tests/recovery","isolation":"tests/test_isolation"}
def count(xml):
    root=ET.parse(xml).getroot(); suites=[root] if root.tag=="testsuite" else list(root)
    return {k:sum(int(x.attrib.get(k,0)) for x in suites) for k in ("tests","failures","errors","skipped")}
results=[]
for group in sys.argv[1:] or list(GROUPS):
    if group not in GROUPS: raise SystemExit("unknown group: "+group)
    xml=REPORTS/("pytest-v101-"+group+".xml")
    cmd=[sys.executable,"-m","pytest","-p","no:cacheprovider","-q",str(ROOT/GROUPS[group]),"--junitxml",str(xml)]
    run=subprocess.run(cmd,cwd=str(ROOT.parents[1]),env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1"),text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    results.append({"group":group,"command":" ".join(cmd),"exit_code":run.returncode,"duration_seconds":0,"output":run.stdout,**count(xml)})
payload={"runs":results};(REPORTS/"TEST_RESULTS.json").write_text(json.dumps(payload,indent=2,sort_keys=True)+"\n",encoding="utf-8")
lines=["# v1.0.1 test results","","| Group | Exit | Tests | Failures | Errors |","|---|---:|---:|---:|---:|"]
for r in results: lines.append("| %s | %d | %d | %d | %d |"%(r["group"],r["exit_code"],r["tests"],r["failures"],r["errors"]))
(REPORTS/"TEST_RESULTS.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
sys.exit(any(r["exit_code"] for r in results))
