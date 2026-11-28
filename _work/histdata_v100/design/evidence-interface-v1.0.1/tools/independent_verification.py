#!/usr/bin/env python3
"""Execute the Stage 2 and preserved project regression gates separately."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
REPORTS = ROOT / "reports"
PY = sys.executable
STAGE_TEST = str(ROOT / "tests")
COMMANDS = [
    ("stage2_unit", [PY,"-m","pytest","-p","no:cacheprovider","-q",str(ROOT/"tests/unit")]),
    ("stage2_security", [PY,"-m","pytest","-p","no:cacheprovider","-q",str(ROOT/"tests/security")]),
    ("stage2_adversarial", [PY,"-m","pytest","-p","no:cacheprovider","-q",str(ROOT/"tests/adversarial")]),
    ("stage2_property", [PY,"-m","pytest","-p","no:cacheprovider","-q",str(ROOT/"tests/property")]),
    ("stage2_recovery", [PY,"-m","pytest","-p","no:cacheprovider","-q",str(ROOT/"tests/recovery")]),
    ("stage2_integration", [PY,"-m","pytest","-p","no:cacheprovider","-q",str(ROOT/"tests/integration")]),
    ("stage2_all", [PY,"-m","pytest","-p","no:cacheprovider","-q",STAGE_TEST]),
    ("stage2_static", [PY,str(ROOT/"tools/static_audit.py")]),
    ("stage2_compile", [PY,str(ROOT/"tools/compile_check.py")]),
    ("stage2_mutation", [PY,str(ROOT/"tools/mutation_checks.py")]),
    ("application_tests", [PY,"-m","pytest","-p","no:cacheprovider","-q","tests","--ignore=trust-validation-harness-v0.1.0","--ignore=trust-validation-harness-v0.1.1","--ignore=trust-validation-harness-v0.1.2","--ignore=trust-validation-harness-v0.1.2.zip-smoke","--ignore=design"]),
    ("harness_v010", [PY,"-m","pytest","-p","no:cacheprovider","-q","trust-validation-harness-v0.1.0/tests"]),
    ("harness_v011", [PY,"-m","pytest","-p","no:cacheprovider","-q","trust-validation-harness-v0.1.1/tests"]),
    ("application_static_audit", [PY,"tools/static_audit.py"]),
    ("documentation_audit", [PY,"tools/documentation_audit.py"]),
    ("arithmetic_audit", [PY,"tools/documentation_arithmetic_audit.py"]),
]
results = []
env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
for name, cmd in COMMANDS:
    start=time.time()
    proc=subprocess.run(cmd,cwd=str(REPO),env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    found=re.findall(r"(\d+) passed(?:, (\d+) skipped)?",proc.stdout)
    summary=("%s passed%s"%(found[-1][0], (", %s skipped"%found[-1][1]) if found[-1][1] else "")) if found else proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else "no output"
    results.append({"name":name,"command":" ".join(cmd),"exit_code":proc.returncode,"result":summary,"duration_seconds":round(time.time()-start,3),"output":proc.stdout})
    print("%s exit=%d"%(name,proc.returncode))
    (REPORTS/(name+".txt")).write_text(proc.stdout,encoding="utf-8")
with tempfile.TemporaryDirectory(prefix="harness-v012-", dir=str(REPORTS)) as tmp:
    archive=REPO/"APEX-1M-Trust-Validation-Harness-v0.1.2.zip"
    with zipfile.ZipFile(str(archive)) as zf:
        zf.extractall(tmp)
    tests=Path(tmp)/"trust-validation-harness-v0.1.2"/"tests"
    cmd=[PY,"-m","pytest","-p","no:cacheprovider","-q",str(tests)]
    start=time.time()
    proc=subprocess.run(cmd,cwd=tmp,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    found=re.findall(r"(\d+) passed(?:, (\d+) skipped)?",proc.stdout)
    summary=("%s passed%s"%(found[-1][0], (", %s skipped"%found[-1][1]) if found[-1][1] else "")) if found else proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else "no output"
    results.append({"name":"harness_v012","command":" ".join(cmd),"exit_code":proc.returncode,"result":summary,"duration_seconds":round(time.time()-start,3),"output":proc.stdout,"source":"temporary extraction of protected APEX-1M-Trust-Validation-Harness-v0.1.2.zip"})
    print("harness_v012 exit=%d"%proc.returncode)
    (REPORTS/"harness_v012.txt").write_text(proc.stdout,encoding="utf-8")
for name, cmd in (("protected_hashes",[PY,str(ROOT/"tools/verify_protected.py")]),):
    proc=subprocess.run(cmd,cwd=str(REPO),env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    results.append({"name":name,"command":" ".join(cmd),"exit_code":proc.returncode,"result":proc.stdout.strip(),"duration_seconds":0,"output":proc.stdout})
    print("%s exit=%d"%(name,proc.returncode))
out={"runs":results,"all_commands_exit_zero":all(r["exit_code"]==0 for r in results)}
(REPORTS/"INDEPENDENT_VERIFICATION.json").write_text(json.dumps(out,indent=2,sort_keys=True)+"\n",encoding="utf-8")
lines=["# Independent verification", "", "Every command is recorded separately. Full stdout is stored in the matching `*_*.txt` report and JSON. Test counts are parsed from the actual pytest output.", "", "| Gate | Result | Exit | Command |", "|---|---|---:|---|"]
for r in results: lines.append("| %s | %s | %d | `%s` |"%(r["name"],r.get("result",""),r["exit_code"],r["command"].replace("|","\\|")))
(REPORTS/"INDEPENDENT_VERIFICATION.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
sys.exit(any(r["exit_code"] for r in results))
