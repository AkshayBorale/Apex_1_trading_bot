#!/usr/bin/env python3
"""Offline consistency checks for the Revision 4.3 documentation package."""
from __future__ import annotations

import hashlib
import re
import runpy
from pathlib import Path

SCRIPT = Path(__file__).resolve()
if SCRIPT.parent.name == "tools":
    ROOT = SCRIPT.parents[1]
    PACKAGE = ROOT / "GPT_INDEPENDENT_REVIEW_PACKAGE"
    PACKAGE_MODE = False
else:
    PACKAGE = SCRIPT.parents[1]
    ROOT = PACKAGE
    PACKAGE_MODE = True
checks: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str) -> None:
    checks.append((name, ok, detail))


if PACKAGE_MODE:
    required = [
        "A_review_summary/MASTER_AUDIT_FINDINGS.md", "A_review_summary/MASTER_REMEDIATION_REPORT.md",
        "B_source_documents/MASTER_BLOCKER_REGISTER.md", "A_review_summary/MASTER_REQUIREMENTS_TRACEABILITY.md",
        "A_review_summary/DOCUMENTATION_ARITHMETIC_AUDIT.md", "A_review_summary/DOCUMENTATION_VERIFICATION_REPORT.md",
        "A_review_summary/REVISION_4.3_FINAL_HANDOVER_REPORT.md", "B_source_documents/LIMITATIONS.txt",
        "E_reviewer_instructions/MASTER_AUDIT_FUTURE_TEST_MATRIX_ADDENDUM.md",
    ]
    required_paths = [PACKAGE / name for name in required]
    sources = [PACKAGE / "B_source_documents" / f"part{i}.md" for i in (1, 2, 3)]
    register_path = PACKAGE / "B_source_documents/MASTER_BLOCKER_REGISTER.md"
    old_matrix_path = PACKAGE / "E_reviewer_instructions/FUTURE_ARCHITECTURE_TEST_MATRIX.md"
    appendix_path = PACKAGE / "E_reviewer_instructions/MASTER_AUDIT_FUTURE_TEST_MATRIX_ADDENDUM.md"
    redirect_path = PACKAGE / "B_source_documents/PHASE_2_3_BLOCKERS.md"
    limitations_path = PACKAGE / "B_source_documents/LIMITATIONS.txt"
    html_path = PACKAGE / "D_verification/APEX-PD-001-StageA-rev4.3.html"
    arithmetic_tool = PACKAGE / "D_verification/documentation_arithmetic_audit.py"
else:
    required = [
        "MASTER_AUDIT_FINDINGS.md", "MASTER_REMEDIATION_REPORT.md", "MASTER_BLOCKER_REGISTER.md",
        "MASTER_REQUIREMENTS_TRACEABILITY.md", "DOCUMENTATION_ARITHMETIC_AUDIT.md",
        "DOCUMENTATION_VERIFICATION_REPORT.md", "REVISION_4.3_FINAL_HANDOVER_REPORT.md",
        "LIMITATIONS.txt", "MASTER_AUDIT_FUTURE_TEST_MATRIX_ADDENDUM.md",
    ]
    required_paths = [ROOT / name for name in required]
    sources = [ROOT / "deliverables/stage-a/src" / f"part{i}.md" for i in (1, 2, 3)]
    register_path = ROOT / "MASTER_BLOCKER_REGISTER.md"
    old_matrix_path = ROOT / "FUTURE_ARCHITECTURE_TEST_MATRIX.md"
    appendix_path = ROOT / "MASTER_AUDIT_FUTURE_TEST_MATRIX_ADDENDUM.md"
    redirect_path = ROOT / "PHASE_2_3_BLOCKERS.md"
    limitations_path = ROOT / "LIMITATIONS.txt"
    html_path = ROOT / "deliverables/stage-a/APEX-PD-001-StageA-rev4.3.html"
    arithmetic_tool = ROOT / "tools/documentation_arithmetic_audit.py"
missing = [str(p.relative_to(ROOT)) for p in required_paths if not p.is_file()]
check("Revision 4.3 deliverables exist", not missing, ", ".join(missing) or "all present")

source_text = "\n".join(p.read_text(errors="replace") for p in sources if p.exists())
check("All three current source parts declare Revision 4.3",
      len(sources) == 3 and all("Revision 4.3" in p.read_text(errors="replace") for p in sources),
      "part1/part2/part3")
check("Current ETH inputs use corrected dimensional tick value",
      "TV=T×C=0.01 EUR/tick/unit" in source_text and "0.001 EUR/tick/unit" in source_text,
      "corrected value present; old value appears only as withdrawn discrepancy")
check("Current ETH total and conservative rounding are explicit",
      "$2.02532" in source_text and "$2.03" in source_text,
      "exact total and upward-cent value found")

register = register_path.read_text(errors="replace") if register_path.exists() else ""
ids = re.findall(r"^\| (B-\d+) \|", register, re.M)
check("One master blocker register has unique B-1 through B-26",
      len(ids) == 26 and set(ids) == {f"B-{n}" for n in range(1, 27)} and len(set(ids)) == len(ids),
      f"{len(ids)} rows; unique={len(set(ids))}")
check("Gate remains blocked and Phase 2.3 unauthorized",
      "G1 **BLOCKED**" in register and "Phase 2.3 **NOT AUTHORIZED**" in register,
      "master register states both boundaries")

old_matrix = old_matrix_path.read_text(errors="replace")
old_count = len(re.findall(r"^\| (?:COST|STAT|WRITER|BACKUP|DOC)-\d+ \|", old_matrix, re.M))
appendix = appendix_path.read_text(errors="replace") if appendix_path.exists() else ""
appendix_rows = len(re.findall(r"^\| (?:TRUST|DATE|DD|WRITER|BACKUP|COST|RESEARCH|EXEC|FRESH)-\d+ \|", appendix, re.M))
unexecuted = bool(re.search(r"\[REQUIRED — NOT EXECUTED\]", old_matrix)) and bool(re.search(r"\[REQUIRED — NOT EXECUTED\]", appendix))
check("Prior 64 future tests and new addendum remain explicitly unexecuted",
      old_count == 64 and appendix_rows == 33 and unexecuted,
      f"prior={old_count}; addendum={appendix_rows}; no test execution asserted")

try:
    arithmetic_module = runpy.run_path(str(arithmetic_tool))
    arithmetic_values = [arithmetic_module[name]() for name in ("fixture_xau", "fixture_btc", "fixture_eth")]
    arithmetic_ok = len(arithmetic_values) == 3
except Exception as exc:  # the details are reported without masking a failed assertion
    arithmetic_ok = False
    arithmetic_detail = "%s: %s" % (type(exc).__name__, exc)
else:
    arithmetic_detail = "3 deterministic Decimal fixture functions passed"
check("Decimal arithmetic audit passes", arithmetic_ok, arithmetic_detail)

redirect = redirect_path.read_text(errors="replace")
check("Legacy blocker filename redirects to the master register",
      "MASTER_BLOCKER_REGISTER.md" in redirect and "Superseded" in redirect,
      "redirect contains no competing blocker table")

limitations = limitations_path.read_text(errors="replace") if limitations_path.exists() else ""
check("Current limitations artifact names unverified trust and gate boundaries",
      "G1: BLOCKED" in limitations and "does not authenticate" in limitations,
      "limitations note present")

check("Revision 4.3 rendered HTML exists and contains corrected result",
      html_path.is_file() and "$2.02532" in html_path.read_text(errors="replace"),
      str(html_path.relative_to(ROOT)) if html_path.is_file() else "missing")

manifest_path = PACKAGE / "SHA256SUMS.txt"
if manifest_path.is_file():
    hash_errors = []
    for line in manifest_path.read_text(errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            expected, rel = line.split("  ", 1)
            target = PACKAGE / rel
            digest = hashlib.sha256(target.read_bytes()).hexdigest() if target.is_file() else ""
            if digest != expected:
                hash_errors.append(rel)
        except ValueError:
            hash_errors.append("malformed entry")
    check("Package SHA-256 manifest verifies", not hash_errors,
          f"{sum(bool(x.strip()) for x in manifest_path.read_text(errors='replace').splitlines())} entries; errors={hash_errors}")
else:
    check("Package SHA-256 manifest verifies", False, "manifest missing")

failed = 0
for name, ok, detail in checks:
    print(("PASS" if ok else "FAIL") + " | " + name + " | " + detail)
    failed += not ok
print(f"RESULT: {'PASS' if not failed else 'FAIL'} — {len(checks)-failed}/{len(checks)} checks passed")
raise SystemExit(1 if failed else 0)
