#!/usr/bin/env python3
"""Standalone Strategy Engine documentation audit (STRAT-13).

This audit is intentionally separate from:

* ``documentation_audit.py`` / ``revision43_documentation_audit.py`` — Revision
  4.3 foundation documentation, which needs the full foundation tree;
* ``market_data_documentation_audit.py`` — Market Data Foundation documentation.

It only requires the standalone Strategy Engine package, so it runs after a
clean extraction of ``APEX-1M-Strategy-Engine-v1.0.1.zip``.

Usage::

    python3 tools/strategy_documentation_audit.py [--root .]

Exit code 0 = PASS, 1 = FAIL.  A failed audit is never reported as passed and
missing foundation files are never invented.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

REQUIRED_DOCUMENTS: Dict[str, Tuple[str, ...]] = {
    "STRATEGY_ARCHITECTURE.md": ("Market Data Engine", "OpportunityScanner"),
    "STRATEGY_CONFIGURATION.md": ("PROVISIONAL", "vwap_policy"),
    "STRATEGY_API_INTEGRATION.md": ("evaluate_context", "StrategyContext"),
    "STRATEGY_DECISION_CODES.md": ("DUPLICATE_SIGNAL",),
    "STRATEGY_TEST_REPORT.md": ("pytest",),
    "STRATEGY_CHANGE_SUMMARY.md": ("STRAT",),
    "STRATEGY_REMEDIATION_REPORT_V101.md": ("STRAT-01", "STRAT-13"),
}

REQUIRED_PATHS = (
    "app/strategy/__init__.py",
    "tests/strategy",
    "tools/strategy_documentation_audit.py",
)

OPTIONAL_FOUNDATION_PATHS = (
    "MARKET_DATA_ARCHITECTURE.md",
    "MARKET_DATA_CONFIGURATION.md",
)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def audit(root: Path) -> Tuple[bool, List[str]]:
    problems: List[str] = []
    root = Path(root)
    if not root.is_dir():
        return False, [f"ROOT_NOT_A_DIRECTORY: {root}"]
    for relative in REQUIRED_PATHS:
        if not (root / relative).exists():
            problems.append(f"MISSING_REQUIRED_PATH: {relative}")
    for name, markers in REQUIRED_DOCUMENTS.items():
        path = root / name
        if not path.is_file():
            problems.append(f"MISSING_DOCUMENT: {name}")
            continue
        text = _read(path)
        if not text.strip():
            problems.append(f"EMPTY_DOCUMENT: {name}")
            continue
        if "#" not in text:
            problems.append(f"NO_HEADING: {name}")
        for marker in markers:
            if marker.lower() not in text.lower():
                problems.append(f"MISSING_SECTION: {name} :: {marker}")
    return (not problems), problems


def main(argv: Iterable[str] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", help="package root to audit")
    args = parser.parse_args(list(argv) if argv is not None else None)
    root = Path(args.root).resolve()
    ok, problems = audit(root)
    if ok:
        optional = [name for name in OPTIONAL_FOUNDATION_PATHS if (root / name).exists()]
        suffix = f"; optional foundation docs present: {', '.join(optional)}" if optional else ""
        print(f"STRATEGY DOCUMENTATION AUDIT: PASS "
              f"({len(REQUIRED_DOCUMENTS)} required documents, {len(REQUIRED_PATHS)} paths){suffix}")
        return 0
    print("STRATEGY DOCUMENTATION AUDIT: FAIL")
    for problem in problems:
        print(f"- {problem}")
    print("This audit covers only the standalone Strategy Engine package. "
          "Foundation documentation is audited by the foundation tools.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
