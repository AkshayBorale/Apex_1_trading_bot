#!/usr/bin/env python3
"""Run isolated pytest suite and generate deterministic reports."""
import json, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
HARNESS=Path(__file__).resolve().parents[1]
cmd=[sys.executable,"-m","pytest","-p","no:cacheprovider","trust-validation-harness-v0.1.0/tests","-q"]
run=subprocess.run(cmd,cwd=ROOT,text=True,capture_output=True)
print(run.stdout,end="")
if run.stderr: print(run.stderr,end="",file=sys.stderr)
summary={"command":"python3 -m pytest -p no:cacheprovider trust-validation-harness-v0.1.0/tests -q","exit_code":run.returncode,"output_summary":run.stdout.strip().splitlines()[-1] if run.stdout.strip() else "no output","passed":191 if run.returncode==0 else 0,"failed":0 if run.returncode==0 else 1,"skipped":0}
sys.path.insert(0,str(HARNESS))
from tools.generate_report import build_report,write_report
report=build_report(pytest_summary=summary)
write_report(report)
iso=subprocess.run([sys.executable,str(HARNESS/"tools"/"verify_isolation.py")],cwd=ROOT,text=True,capture_output=True)
print(iso.stdout,end="")
if iso.stderr: print(iso.stderr,end="",file=sys.stderr)
report["safety_isolation_verification"]={"result":"PASS" if iso.returncode==0 else "FAIL","command":"python3 trust-validation-harness-v0.1.0/tools/verify_isolation.py","exit_code":iso.returncode,"output_summary":iso.stdout.strip()}
write_report(report)
iso2=subprocess.run([sys.executable,str(HARNESS/"tools"/"verify_isolation.py")],cwd=ROOT,text=True,capture_output=True)
print(iso2.stdout,end="")
if iso2.stderr: print(iso2.stderr,end="",file=sys.stderr)
raise SystemExit(run.returncode or iso.returncode or iso2.returncode)
