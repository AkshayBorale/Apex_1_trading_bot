#!/usr/bin/env python3
"""Temporary isolated mutations for TVH-121..124; source copy is discarded."""
from pathlib import Path
import json, shutil, subprocess, sys, tempfile, xml.etree.ElementTree as ET
PKG=Path(__file__).resolve().parents[1]
CASES=[
 ("TVH-121","harness/state_store.py","if existing:\n                conn.rollback(); return decide(Outcome.REJECT_REPLAY if existing[0]==capture.payload_hash else Outcome.REJECT_TAMPERED_EVIDENCE)","if existing:\n                conn.rollback(); return decide()","tests/test_reservation_replay.py","test_A02_same_capture_replay_rejected"),
 ("TVH-122","harness/completeness.py","if isinstance(expected_account,str) and isinstance(e.account_id,str) and e.account_id!=expected_account:","if False and isinstance(expected_account,str) and isinstance(e.account_id,str) and e.account_id!=expected_account:","tests/test_account_binding.py","test_B02_foreign_account_completeness_rejected"),
 ("TVH-123","harness/evidence.py","return isinstance(value,datetime) and value.tzinfo is not None and value.utcoffset() is not None","return True","tests/test_malformed_evidence.py","test_C02_missing_account_timestamp_rejected"),
 ("TVH-124","harness/freshness.py","if age<0 or age>max_age_seconds: reasons.append(Outcome.REJECT_STALE)","if age<0: reasons.append(Outcome.REJECT_STALE)","tests/test_drawdown_freshness.py","test_D02_fresh_account_with_stale_positions_rejected"),
]
def counts(xml):
 root=ET.parse(xml).getroot(); suites=[root] if root.tag=="testsuite" else list(root.iter("testsuite"))
 cases=[c for s in suites for c in s.findall("testcase")]
 return {"collected":len(cases),"failed":sum(c.find("failure") is not None for c in cases),"errors":sum(c.find("error") is not None for c in cases),"skipped":sum(c.find("skipped") is not None for c in cases),"names":[c.attrib.get("name","") for c in cases]}
def main():
 results=[]
 with tempfile.TemporaryDirectory(prefix="mutation-",dir=PKG/"reports") as scratch:
  root=Path(scratch)
  for finding,rel,old,new,test_file,test_name in CASES:
   case=root/finding; shutil.copytree(PKG,case,ignore=shutil.ignore_patterns("reports"))
   source=case/rel; text=source.read_text(encoding="utf-8")
   if old not in text: results.append({"finding":finding,"status":"UNAVAILABLE","reason":"mutation target not found"}); continue
   source.write_text(text.replace(old,new,1),encoding="utf-8")
   junit=case/"mutation.xml"
   cmd=[sys.executable,"-m","pytest","-p","no:cacheprovider",f"--junitxml={junit}",str(case/test_file),"-k",test_name,"-q"]
   run=subprocess.run(cmd,cwd=case,text=True,capture_output=True,timeout=60)
   actual=counts(junit) if junit.exists() else {"collected":0,"failed":0,"errors":1,"skipped":0,"names":[]}
   found=any(test_name in name for name in actual["names"])
   killed=found and (actual["failed"]+actual["errors"]>0) and run.returncode!=0
   results.append({"finding":finding,"mutation":f"{rel}: {old!r} -> {new!r}","test_command":" ".join(cmd),"exit_code":run.returncode,"counts":actual,"status":"KILLED" if killed else "SURVIVED","stdout":run.stdout,"stderr":run.stderr})
 status="PASS" if len(results)==len(CASES) and all(r["status"]=="KILLED" for r in results) else "FAIL"
 report={"status":status,"isolated_copy":True,"original_files_modified":False,"mutations":results}
 (PKG/"reports"/"mutation-results.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n",encoding="utf-8")
 print(json.dumps({"status":status,"mutations":[{"finding":r["finding"],"status":r["status"],"exit_code":r.get("exit_code")} for r in results]},indent=2))
 return 0 if status=="PASS" else 1
if __name__=="__main__": raise SystemExit(main())
