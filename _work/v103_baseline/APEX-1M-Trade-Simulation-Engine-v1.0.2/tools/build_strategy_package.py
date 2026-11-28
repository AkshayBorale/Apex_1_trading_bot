"""Build the standalone Strategy Engine ZIP and its SHA-256 manifest.

Only milestone-relevant material is packaged: the application, the full test
suite, the strategy tools, the documentation and the synthetic reports.
Historical snapshot archives, harness copies, caches and VCS data are excluded.
"""
from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "APEX-1M-Strategy-Engine-v1.0.1"
ZIP_PATH = ROOT.parent / f"{NAME}.zip"
MANIFEST = ROOT / "STRATEGY_V101_PACKAGE_SHA256.txt"

INCLUDE_FILES = (
    "requirements.txt",
    "requirements-ci.txt",
    "STRATEGY_ARCHITECTURE.md",
    "STRATEGY_CONFIGURATION.md",
    "STRATEGY_API_INTEGRATION.md",
    "STRATEGY_DECISION_CODES.md",
    "STRATEGY_TEST_REPORT.md",
    "STRATEGY_CHANGE_SUMMARY.md",
    "STRATEGY_REMEDIATION_REPORT_V101.md",
    "STRATEGY_SYNTHETIC_REPLAY_COMPARISON_V101.md",
    "STRATEGY_PROTECTED_HASH_COMPARISON_V101.md",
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
            if path.parent.name == "strategy" and path.name == "support.py":
                pass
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
    size = ZIP_PATH.stat().st_size
    print(f"files={len(payload) + 1}")
    print(f"zip={ZIP_PATH.name}")
    print(f"bytes={size}")
    print(f"sha256={digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
