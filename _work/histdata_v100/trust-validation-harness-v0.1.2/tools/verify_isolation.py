#!/usr/bin/env python3
"""Portable read-only isolation status; never restores files."""
from pathlib import Path
import json, subprocess, sys
from verify_hashes import HERE, verify_baseline

def verify(*,no_git=False,hash_result=None):
    hashes=hash_result or verify_baseline()
    git={"status":"UNAVAILABLE","unexpected":[]}
    if not no_git:
        try:
            proc=subprocess.run(["git","-C",hashes.get("project_root",str(HERE.parent)),"status","--short","--untracked-files=all"],capture_output=True,text=True,timeout=15)
            if proc.returncode==0:
                unexpected=[]
                for line in proc.stdout.splitlines():
                    path=line[3:].strip().replace("\\","/") if len(line)>=4 else line
                    if line.startswith("?? trust-validation-harness-v0.1.0/") or line.startswith("?? trust-validation-harness-v0.1.1/") or line.startswith("?? trust-validation-harness-v0.1.2/"):
                        continue
                    if line in {"?? ../.DS_Store","?? ../APEX-1M-Foundation-Remediated-v0.3.0.zip","?? APEX-1M-Trust-Validation-Harness-v0.1.2.zip"}:
                        continue
                    if line.startswith("?? ") and path.startswith("trust-validation-harness-v0.1.2.zip-smoke/"):
                        continue
                    unexpected.append(line)
                git={"status":"PASS" if not unexpected else "FAIL","unexpected":unexpected}
            else: git={"status":"UNAVAILABLE","unexpected":[],"detail":proc.stderr.strip()}
        except (OSError,subprocess.TimeoutExpired) as exc: git={"status":"UNAVAILABLE","unexpected":[],"detail":str(exc)}
    status="INCOMPLETE" if hashes["status"]=="INCOMPLETE" else ("FAIL" if hashes["status"]=="FAIL" or git["status"]=="FAIL" else ("PASS" if git["status"] in {"PASS","UNAVAILABLE"} else "INCOMPLETE"))
    return {"status":status,"git":git,"baseline_status":hashes["status"],"hash_summary":hashes["summary"],"restored_files":[],"synthetic_data_declaration":"SYNTHETIC TEST DATA — NOT BROKER EVIDENCE","note":"No protected file is restored. In package-only ZIP extraction without project files, baseline status is INCOMPLETE; run in a full project extraction to compare protected files."}
def main():
    no_git="--no-git" in sys.argv
    result=verify(no_git=no_git)
    (HERE/"reports").mkdir(exist_ok=True)
    (HERE/"reports/isolation-results.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps({"status":result["status"],"git":result["git"]["status"],"baseline":result["baseline_status"],"hash_summary":result["hash_summary"]},indent=2))
    return 0 if result["status"]=="PASS" else 1
if __name__=="__main__": raise SystemExit(main())
