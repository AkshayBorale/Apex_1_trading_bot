#!/usr/bin/env python3
"""Build the standalone Historical Data Acquisition v1.0.1 ZIP.

The package ships source, tests, documentation, the acquisition manifests and the
quality/coverage reports.  Raw archives and normalized candles are deliberately
excluded: they are hundreds of megabytes of data, they are already stored under
``data/historical/`` and their location is documented in the handover.
"""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "APEX-1M-Historical-Data-Acquisition-v1.0.1"
ZIP_PATH = ROOT.parent / f"{NAME}.zip"
MANIFEST = ROOT / "HISTDATA_PACKAGE_SHA256.txt"

INCLUDE_FILES = (
    "__init__.py",
    "requirements.txt",
    "requirements-ci.txt",
    "HISTORICAL_DATA_ACQUISITION_V101.md",
    # Required by tools/strategy_documentation_audit.py, which the full test
    # suite runs against the package root.  Without them a clean extraction of
    # this ZIP fails three documentation-audit tests.
    "STRATEGY_API_INTEGRATION.md",
    "STRATEGY_ARCHITECTURE.md",
    "STRATEGY_CHANGE_SUMMARY.md",
    "STRATEGY_CONFIGURATION.md",
    "STRATEGY_DECISION_CODES.md",
    "STRATEGY_REMEDIATION_REPORT_V101.md",
    "STRATEGY_TEST_REPORT.md",
)

INCLUDE_DIRS = (
    "app",
    "tests",
    "tools",
    "docs",
    "reports",
    "data/historical/manifests",
    "data/historical/reports",
)

EXCLUDE_PARTS = {"__pycache__", ".pytest_cache", ".git", ".DS_Store"}
EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".zip", ".csv"}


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
            if path.suffix in EXCLUDE_SUFFIXES:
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
    with zipfile.ZipFile(ZIP_PATH) as archive:
        entries = len(archive.namelist())
        integrity = archive.testzip() is None
    print(f"files={len(payload) + 1}")
    print(f"entries={entries}")
    print(f"zip={ZIP_PATH.name}")
    print(f"bytes={ZIP_PATH.stat().st_size}")
    print(f"sha256={digest}")
    print(f"zip_integrity={'OK' if integrity else 'FAILED'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
