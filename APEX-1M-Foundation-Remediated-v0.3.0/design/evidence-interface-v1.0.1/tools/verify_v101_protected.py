#!/usr/bin/env python3
"""Verify every file that existed before v1.0.1 against its captured SHA-256."""
import hashlib,json,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; REPO=ROOT.parents[1]
rows=[]
for entry in json.loads((ROOT/"reports/PREIMPLEMENTATION_INVENTORY.json").read_text())["entries"]:
    path=REPO/entry["path"]; actual=hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
    rows.append({"path":entry["path"],"expected":entry["sha256"],"actual":actual,"matches":actual==entry["sha256"]})
bad=[r for r in rows if not r["matches"]]
git=subprocess.run(["git","status","--porcelain","--untracked-files=all"],cwd=str(REPO),text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
result={"baseline_count":len(rows),"match_count":len(rows)-len(bad),"mismatches":bad,"git_status":git.stdout}
(ROOT/"reports/PROTECTED_FILE_HASH_REPORT.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")
(ROOT/"PROTECTED_FILE_HASH_REPORT.md").write_text("# Protected file hash report\n\n- Baseline files: %d\n- Matching hashes: %d\n- Mismatches: %d\n"%(len(rows),len(rows)-len(bad),len(bad)),encoding="utf-8")
print("Protected hashes: %d/%d match"%(len(rows)-len(bad),len(rows)))
sys.exit(bool(bad))
