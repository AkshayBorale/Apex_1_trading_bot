#!/usr/bin/env python3
"""Regenerate the human test report from stored actual command records."""
import json
from pathlib import Path
root = Path(__file__).resolve().parents[1]
data = json.loads((root / "reports/TEST_RESULTS.json").read_text())
lines = ["# Stage 2 Test Results", "", "Counts are generated from JUnit XML.", "", "| Group | Exit | Tests | Failures | Errors | Skipped |", "|---|---:|---:|---:|---:|---:|"]
for r in data["runs"]:
    lines.append("| %s | %s | %s | %s | %s | %s |" % tuple(r[k] for k in ("group", "exit_code", "tests", "failures", "errors", "skipped")))
(root / "reports/TEST_RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
