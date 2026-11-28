#!/usr/bin/env python3
"""Build the standalone Trade Simulation Engine ZIP and SHA-256 manifest."""
from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "APEX-1M-Trade-Simulation-Engine-v1.0.3"
ZIP_PATH = ROOT.parent / f"{NAME}.zip"
MANIFEST = ROOT / "SIMULATION_PACKAGE_SHA256.txt"

INCLUDE_FILES = (
    "requirements.txt",
    "requirements-ci.txt",
    "SIMULATION_IMPLEMENTATION_DESIGN.md",
    "SIMULATION_REMEDIATION_REPORT_V101.md",
    "SIMULATION_REMEDIATION_REPORT_V103.md",
    "SIMULATION_RELEASE_NOTES_V103.md",
    "SIMULATION_RISK_APPROVAL_INTEGRATION.md",
    "SIMULATION_CROSS_MIDNIGHT_DRAWDOWN_REPORT.md",
    "SIMULATION_DATABASE_NON_MUTATION_REPORT.md",
    "SIMULATION_VARIABLE_SPREAD_TEST_REPORT.md",
    "SIMULATION_ARCHITECTURE.md",
    "SIMULATION_API_INTERFACE.md",
    "SIMULATION_EXECUTION_COST_MODEL.md",
    "SIMULATION_TEST_REPORT.md",
    "SIMULATION_CHANGE_SUMMARY.md",
    "SIMULATION_LIMITATIONS.md",
    "SIMULATION_PROTECTED_HASH_COMPARISON.md",
    "SIMULATION_SYNTHETIC_REPORT.md",
    "SIMULATION_OFFLINE_AUDIT_OUTPUT.txt",
    "STRATEGY_ARCHITECTURE.md",
    "STRATEGY_CONFIGURATION.md",
    "STRATEGY_API_INTEGRATION.md",
    "STRATEGY_DECISION_CODES.md",
    "STRATEGY_TEST_REPORT.md",
    "STRATEGY_CHANGE_SUMMARY.md",
    "STRATEGY_REMEDIATION_REPORT_V101.md",
)

INCLUDE_DIRS = ("app", "tests", "tools", "reports")
EXCLUDE_PARTS = {"__pycache__", ".pytest_cache", ".git", ".DS_Store"}


def iter_payload():
    for name in INCLUDE_FILES:
        path = ROOT / name
        if path.exists():
            yield path
    for directory in INCLUDE_DIRS:
        base = ROOT / directory
        if not base.exists():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            if any(part in EXCLUDE_PARTS for part in path.parts):
                continue
            if path.suffix in (".pyc", ".pyo"):
                continue
            yield path


def main() -> int:
    payload = sorted(set(iter_payload()))
    lines = []
    for path in payload:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{digest}  {path.relative_to(ROOT).as_posix()}")
    MANIFEST.write_text("\n".join(lines) + "\n", encoding="utf-8")

    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in payload:
            archive.write(path, f"{NAME}/{path.relative_to(ROOT).as_posix()}")
        archive.write(MANIFEST, f"{NAME}/{MANIFEST.name}")

    digest = hashlib.sha256(ZIP_PATH.read_bytes()).hexdigest()
    print(f"files={len(payload) + 1}")
    print(f"zip={ZIP_PATH.name}")
    print(f"bytes={ZIP_PATH.stat().st_size}")
    print(f"sha256={digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
