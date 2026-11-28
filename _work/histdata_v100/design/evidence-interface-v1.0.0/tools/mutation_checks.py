#!/usr/bin/env python3
"""Small isolated mutation probes: critical negative tests must detect weakened checks."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PROBES = [
    ("identity_binding", "evidence_interface/identity.py", "elif expected.capture_id != envelope.capture_id:", "elif False and expected.capture_id != envelope.capture_id:", "tests/security/test_identity_provenance.py", ""),
    ("completeness_marker", "evidence_interface/completeness.py", '"QUERY_COMPLETE_V1"', '"ANY_MARKER"', "tests/unit/test_completeness.py", ""),
    ("freshness_age", "evidence_interface/freshness.py", "age > max_age", "False and age > max_age", "tests/unit/test_freshness_sequence.py", ""),
]

results = []
for name, rel, old, new, testpath, testname in PROBES:
    with tempfile.TemporaryDirectory(prefix="mutation-", dir=str(ROOT / "reports")) as tmp:
        clone = Path(tmp)
        shutil.copytree(ROOT / "evidence_interface", clone / "evidence_interface")
        shutil.copytree(ROOT / "tests", clone / "tests", ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        source = clone / rel
        text = source.read_text(encoding="utf-8")
        if old not in text:
            results.append({"mutation": name, "detected": False, "reason": "mutation target not found"})
            continue
        source.write_text(text.replace(old, new, 1), encoding="utf-8")
        node = testpath + ("::" + testname if testname else "")
        cmd = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", node]
        p = subprocess.run(cmd, cwd=str(clone), text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        detected = p.returncode != 0 and " failed" in p.stdout
        results.append({"mutation": name, "command": " ".join(cmd), "exit_code": p.returncode, "detected": detected, "output": p.stdout})

out = {"probes": results, "all_mutations_detected": bool(results) and all(x.get("detected") for x in results)}
(ROOT / "reports/MUTATION_RESULTS.json").write_text(json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print("Mutation probes: %d/%d detected" % (sum(bool(x.get("detected")) for x in results), len(results)))
sys.exit(not out["all_mutations_detected"])
