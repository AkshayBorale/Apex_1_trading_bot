#!/usr/bin/env python3
"""Portable, read-only baseline verification. No restore/write outside v0.1.1."""
from pathlib import Path
import hashlib, json, subprocess, sys

HERE=Path(__file__).resolve().parents[1]
ROOT=HERE.parent
INVENTORY=HERE/"BASELINE_INVENTORY.md"

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
    return h.hexdigest()

def read_section(text, heading):
    start=text.find(heading)
    if start<0: return None
    end=text.find("\n## ",start+1)
    section=text[start:] if end<0 else text[start:end]
    rows={}
    for line in section.splitlines():
        if line.startswith("| `"):
            parts=[p.strip() for p in line.strip("| ").split("|")]
            if len(parts)>=2:
                rows[parts[0].strip("`")]=parts[1].strip("`")
    return rows

def verify():
    result={"status":"INCOMPLETE","git_status":"UNAVAILABLE","protected":{"status":"INCOMPLETE","checked":0,"mismatches":[]},"historical":{"status":"INCOMPLETE","checked":0,"mismatches":[]},"git_scope":{"status":"NOT_CHECKED","unexpected":[]},"restored_files":[]}
    if not INVENTORY.is_file(): result["reason"]="baseline inventory missing"; return result
    text=INVENTORY.read_text(encoding="utf-8")
    protected=read_section(text,"## Protected project SHA-256 baseline")
    historical=read_section(text,"## Historical v0.1.0 file SHA-256 baseline")
    if not protected or not historical: result["reason"]="baseline sections missing or empty"; return result
    for label,rows,slot in (("protected",protected,"protected"),("historical",historical,"historical")):
        mismatches=[]
        for rel,expected in rows.items():
            target=ROOT/rel
            actual=sha(target) if target.is_file() else None
            if actual!=expected: mismatches.append({"path":rel,"expected":expected,"actual":actual})
        result[slot]={"status":"PASS" if not mismatches else "FAIL","checked":len(rows),"mismatches":mismatches}
    try:
        proc=subprocess.run(["git","-C",str(ROOT),"status","--short","--untracked-files=all"],capture_output=True,text=True,timeout=10)
        if proc.returncode==0:
            result["git_status"]="AVAILABLE"
            # Existing v0.1.0 historical package was already untracked before this revision.
            unexpected=[]
            for line in proc.stdout.splitlines():
                path=line[3:].strip().replace("\\","/")
                if path.startswith("trust-validation-harness-v0.1.0/") or path.startswith("trust-validation-harness-v0.1.1/") or line == "?? ../.DS_Store":
                    continue
                unexpected.append(line)
            result["git_scope"]={"status":"PASS" if not unexpected else "FAIL","unexpected":unexpected}
        else: result["git_scope"]={"status":"UNAVAILABLE","unexpected":[],"detail":proc.stderr.strip()}
    except (OSError,subprocess.TimeoutExpired) as exc:
        result["git_scope"]={"status":"UNAVAILABLE","unexpected":[],"detail":str(exc)}
    hash_ok=result["protected"]["status"]=="PASS" and result["historical"]["status"]=="PASS"
    git_status=result["git_scope"]["status"]
    result["status"]="PASS" if hash_ok and git_status in {"PASS","UNAVAILABLE"} else ("FAIL" if not hash_ok or git_status=="FAIL" else "INCOMPLETE")
    result["note"]="Git status is supplementary. Hash checks run independently and no file is restored. In ZIP/no-Git use, hashes verify protected contents; Git-only path-scope detection is unavailable."
    return result

def main():
    result=verify(); (HERE/"reports").mkdir(exist_ok=True)
    out=HERE/"reports"/"isolation-results.json"; out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps(result,indent=2,sort_keys=True))
    return 0 if result["status"]=="PASS" else 1
if __name__=="__main__": raise SystemExit(main())
