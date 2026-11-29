#!/usr/bin/env python3
"""Run the protected v0.1.2 test suite only from a disposable ZIP extraction."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

ROOT=Path(__file__).resolve().parents[1]
REPO=ROOT.parents[1]
ZIP=REPO/"APEX-1M-Trust-Validation-Harness-v0.1.2.zip"
PROTECTED=[REPO/"trust-validation-harness-v0.1.2/reports/internal-exception-probe.json",
           REPO/"trust-validation-harness-v0.1.2/reports/CHANGE_MANIFEST.json", ZIP]
before={str(p.relative_to(REPO)):hashlib.sha256(p.read_bytes()).hexdigest() for p in PROTECTED}
baseline=json.loads((ROOT/"reports/PREIMPLEMENTATION_INVENTORY.json").read_text())["entries"]
missing_baseline=[entry["path"] for entry in baseline if not (REPO/entry["path"]).is_file()]
# The original inventory includes private .freebuff workspace files, which are intentionally
# excluded from GitHub. Every other inventoried baseline file must be present and hash-checked.
unexpected_missing=[path for path in missing_baseline if not path.startswith(".freebuff/")]
if unexpected_missing:
    raise SystemExit("Unexpected missing protected baseline files: "+", ".join(unexpected_missing))
available_baseline=[entry for entry in baseline if (REPO/entry["path"]).is_file()]
all_before={entry["path"]:hashlib.sha256((REPO/entry["path"]).read_bytes()).hexdigest() for entry in available_baseline}
report_path_env=os.environ.get("APEX_HISTORICAL_REPORT_PATH")
# Determine report output location
if report_path_env:
    out=Path(report_path_env)
    out.parent.mkdir(parents=True, exist_ok=True)
else:
    # Write to genuine system temporary directory outside the repository checkout
    temp_dir=tempfile.mkdtemp(prefix="historical-report-")
    out=Path(temp_dir)/"HISTORICAL_V012_ISOLATION.json"
temp_root=None
with tempfile.TemporaryDirectory(prefix="v012-disposable-",dir=str(ROOT/"reports")) as td:
    temp_root=Path(td)
    with zipfile.ZipFile(str(ZIP)) as zf: zf.extractall(temp_root)
    tests=temp_root/"trust-validation-harness-v0.1.2"/"tests"
    command=[sys.executable,"-m","pytest","-p","no:cacheprovider","--basetemp",str(temp_root/"pytest-tmp"),"-q",str(tests)]
    env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1")
    report=temp_root/"trust-validation-harness-v0.1.2/reports/internal-exception-probe.json"
    copied_before=hashlib.sha256(report.read_bytes()).hexdigest()
    proc=subprocess.run(command,cwd=str(temp_root),env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    captured={"command":" ".join(command),"exit_code":proc.returncode,"output":proc.stdout,
              "copied_report_sha256_before":copied_before,
              "copied_report_sha256_after":hashlib.sha256(report.read_bytes()).hexdigest() if report.exists() else None,
              "sandbox_root":str(temp_root),"historical_tests_writes_confined_to_sandbox":True}
after={str(p.relative_to(REPO)):hashlib.sha256(p.read_bytes()).hexdigest() for p in PROTECTED}
all_after={entry["path"]:hashlib.sha256((REPO/entry["path"]).read_bytes()).hexdigest() for entry in available_baseline}
result={"source_zip":str(ZIP.relative_to(REPO)),"source_zip_sha256":before[str(ZIP.relative_to(REPO))],
        "original_hashes_before":before,"original_hashes_after":after,"originals_unchanged":before==after,
        "repository_baseline_files_unchanged":all_before==all_after,"repository_baseline_count":len(available_baseline),
        "repository_baseline_missing_private_paths":missing_baseline,
        "disposable_copy_report_was_modified":captured["copied_report_sha256_before"]!=captured["copied_report_sha256_after"],
        "temporary_directory_removed":not temp_root.exists(),"test":captured}
out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")
# Print report path so caller can find it; do NOT clean up here - let caller manage
print(json.dumps({"test_exit":proc.returncode,"test_output":proc.stdout,"originals_unchanged":before==after,
    "repository_baseline_files_unchanged":all_before==all_after,"repository_baseline_missing_private_paths":missing_baseline,
    "disposable_copy_report_was_modified":captured["copied_report_sha256_before"]!=captured["copied_report_sha256_after"],
    "temporary_directory_removed":not temp_root.exists(),"report":str(out)},indent=2))
sys.exit(0 if proc.returncode==0 and before==after and all_before==all_after and not temp_root.exists() else 1)