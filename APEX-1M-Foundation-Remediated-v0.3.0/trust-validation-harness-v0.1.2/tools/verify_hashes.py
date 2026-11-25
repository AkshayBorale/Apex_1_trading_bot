#!/usr/bin/env python3
"""Compare available project files to the preimplementation SHA-256 baseline."""
from pathlib import Path
import hashlib, json
HERE=Path(__file__).resolve().parents[1]
def project_root(start=HERE):
    for candidate in (start,*start.parents):
        if (candidate/"app/risk_engine.py").is_file() and (candidate/"design/trust-boundary-review-v1.0.0").is_dir(): return candidate
    return HERE.parent
ROOT=project_root()
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def verify_baseline():
    baseline=HERE/"baseline-manifest.json"
    if not baseline.is_file(): return {"status":"INCOMPLETE","entries":[],"summary":{"checked":0,"matches":0,"mismatches":0,"missing":0},"reason":"baseline manifest missing"}
    try: data=json.loads(baseline.read_text(encoding="utf-8"))
    except (json.JSONDecodeError,UnicodeDecodeError): return {"status":"INCOMPLETE","entries":[],"summary":{"checked":0,"matches":0,"mismatches":0,"missing":0},"reason":"baseline manifest invalid"}
    entries=[]
    for item in data.get("entries",[]):
        rel=item.get("path"); target=ROOT/rel if isinstance(rel,str) else None
        actual=sha(target) if target is not None and target.is_file() else None
        expected=item.get("sha256")
        match=actual==expected
        entries.append({"path":rel,"expected_sha256":expected,"actual_sha256":actual,"classification":item.get("classification"),"source_version":item.get("source_version"),"result":"MATCH" if match else ("MISSING" if actual is None else "MISMATCH")})
    missing=sum(e["result"]=="MISSING" for e in entries); mismatches=sum(e["result"]=="MISMATCH" for e in entries)
    expected_count=data.get("summary",{}).get("protected",0)+data.get("summary",{}).get("historical_v0_1_0",0)+data.get("summary",{}).get("historical_v0_1_1",0)
    status="INCOMPLETE" if not entries or len(entries)!=expected_count or missing else ("FAIL" if mismatches else "PASS")
    return {"status":status,"project_root":str(ROOT),"baseline_path":str(baseline.relative_to(HERE)),"entries":entries,"summary":{"checked":len(entries),"matches":sum(e["result"]=="MATCH" for e in entries),"mismatches":mismatches,"missing":missing,"expected_entries":expected_count}}
def main():
    result=verify_baseline(); (HERE/"reports").mkdir(exist_ok=True)
    (HERE/"reports/hash-results.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps({"status":result["status"],"summary":result["summary"],"project_root":result.get("project_root")},indent=2))
    return 0 if result["status"]=="PASS" else 1
if __name__=="__main__": raise SystemExit(main())
