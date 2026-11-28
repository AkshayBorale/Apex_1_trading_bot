#!/usr/bin/env python3
"""Compare baseline hashes and Git scope against the preimplementation inventory."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
inventory = json.loads((ROOT / "reports/PREIMPLEMENTATION_INVENTORY.json").read_text())
entries = inventory["entries"]
rows = []
for item in entries:
    path = REPO / item["path"]
    exists = path.is_file()
    digest = hashlib.sha256(path.read_bytes()).hexdigest() if exists else None
    rows.append({"path": item["path"], "classification": item["classification"], "baseline_sha256": item["sha256"], "actual_sha256": digest, "exists": exists, "matches": exists and digest == item["sha256"]})
git = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=str(REPO), text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
changed = []
for line in git.stdout.splitlines():
    path = line[3:].split(" -> ")[-1]
    prefix = REPO.name + "/"
    if path.startswith(prefix):
        path = path[len(prefix):]
    if not path.startswith("design/evidence-interface-v1.0.0/"):
        changed.append(line)
result = {"baseline_count": len(entries), "matches": sum(row["matches"] for row in rows), "mismatches": [row for row in rows if not row["matches"]], "git_status_exit_code": git.returncode, "git_out_of_scope_changes": changed, "git_status": git.stdout}
(ROOT / "reports/PROTECTED_FILE_COMPARISON.json").write_text(json.dumps({"summary": result, "files": rows}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print("Protected baseline: %d/%d hashes match; Git out-of-scope changes: %d" % (result["matches"], result["baseline_count"], len(changed)))
sys.exit(bool(result["mismatches"] or changed or git.returncode))
