#!/usr/bin/env python3
"""Offline consistency audit for the APEX-1M Revision 4.2 review package.

This checks documentation/package state only. It does not inspect or modify
application behavior and does not replace the protected static_audit.py.
"""

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve()
PROJECT_ROOT = SCRIPT.parents[1]
PACKAGE_MODE = PROJECT_ROOT.name == "GPT_INDEPENDENT_REVIEW_PACKAGE"
if PACKAGE_MODE:
    ROOT = PROJECT_ROOT
    PACKAGE = PROJECT_ROOT
else:
    ROOT = PROJECT_ROOT
    PACKAGE = ROOT / "GPT_INDEPENDENT_REVIEW_PACKAGE"
checks: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str) -> None:
    checks.append((name, ok, detail))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


if PACKAGE_MODE:
    current_sources = [PACKAGE / "B_source_documents" / f"part{n}.md" for n in (1, 2, 3)]
    architecture_docs = [PACKAGE / "B_source_documents" / name for name in ("ARCHITECTURE.md", "DATABASE_SCHEMA.md", "CAPITAL_PROTECTION.md")]
    matrix_path = PACKAGE / "E_reviewer_instructions/FUTURE_ARCHITECTURE_TEST_MATRIX.md"
else:
    current_sources = [ROOT / "deliverables/stage-a/src" / f"part{n}.md" for n in (1, 2, 3)]
    architecture_docs = [ROOT / name for name in ("ARCHITECTURE.md", "DATABASE_SCHEMA.md", "CAPITAL_PROTECTION.md")]
    matrix_path = ROOT / "FUTURE_ARCHITECTURE_TEST_MATRIX.md"
reviewer = PACKAGE / "E_reviewer_instructions/REVIEWER_INSTRUCTIONS.md"
blockers = (PACKAGE / "B_source_documents/PHASE_2_3_BLOCKERS.md") if PACKAGE_MODE else ROOT / "PHASE_2_3_BLOCKERS.md"

missing = [str(p.relative_to(ROOT)) for p in current_sources + [reviewer, blockers] if not p.is_file()]
record("Required current source and review files exist", not missing, ", ".join(missing) or "all present")

revision_files = current_sources + [reviewer, blockers] + architecture_docs
bad_revision = [str(p.relative_to(ROOT)) for p in revision_files if p.is_file() and "Revision 4.2" not in p.read_text(errors="replace")]
record("Current source and reviewer documents declare Revision 4.2", not bad_revision, ", ".join(bad_revision) or "all declare Revision 4.2")

register_text = blockers.read_text(errors="replace") if blockers.exists() else ""
ids = re.findall(r"^\| (B-\d+) \|", register_text, re.M)
duplicates = sorted({x for x in ids if ids.count(x) > 1})
expected_ids = {f"B-{n}" for n in range(1, 17)}
record("Exactly one authoritative blocker register with unique IDs", bool(ids) and not duplicates and set(ids) == expected_ids,
       f"{len(ids)} IDs; duplicates={duplicates}; IDs={','.join(ids)}")

# The root register is authoritative; a package mirror is allowed only as a synchronized copy.
mirror = PACKAGE / "B_source_documents/PHASE_2_3_BLOCKERS.md"
mirror_ok = blockers.is_file() and (PACKAGE_MODE or (mirror.is_file() and sha256(mirror) == sha256(blockers)))
record("Blocker register package mirror is byte-identical or is the authoritative package copy", mirror_ok,
       "authoritative package file" if PACKAGE_MODE else ("synchronized mirror" if mirror_ok else "missing or differs"))

active = "\n".join(p.read_text(errors="replace") for p in current_sources if p.exists())
active_lines = []
historical = False
for line in active.splitlines():
    if re.match(r"^#{1,6} ", line):
        heading = line.lower()
        historical = "historical" in heading or "revision history" in heading
    if historical or "historical" in line.lower() or "superseded" in line.lower():
        continue
    active_lines.append(line)
active_text = "\n".join(active_lines)
active_blocker_refs = set(re.findall(r"\bB-\d+\b", active_text))
unknown_blocker_refs = sorted(active_blocker_refs - set(ids))
record("Every active blocker reference resolves to the register", not unknown_blocker_refs,
       f"references={','.join(sorted(active_blocker_refs)) or 'none'}; unknown={unknown_blocker_refs}")

db_names = {"core.db", "evidence.db", "learning.db"}
found_db_names = set(re.findall(r"\b(?:core|evidence|learning)\.db\b", active_text))
record("Three-database architecture names are present", found_db_names == db_names, f"found={sorted(found_db_names)}")

writer_table = "| Process | `core.db` | `evidence.db` | `learning.db` |" in active_text
writer_rows = [line for line in active_text.splitlines() if line.startswith("| `apex-")]
designated = {"apex-gate": 1, "apex-sealer": 2, "apex-learn": 3}
parsed_rows = {}
for row in writer_rows:
    cells = [cell.strip().strip("`") for cell in row.strip().strip("|").split("|")]
    if cells:
        parsed_rows[cells[0]] = cells
writer_ok = writer_table and all(
    process in parsed_rows and len(parsed_rows[process]) > column
    and "sole writer" in parsed_rows[process][column].lower()
    for process, column in designated.items()
)
research_row = parsed_rows.get("apex-research", [])
writer_ok = writer_ok and len(research_row) == 4 and all("read-only" in cell.lower() for cell in research_row[1:])
record("Exactly one designated writer per database; research is read-only", bool(writer_ok),
       "gate/core, sealer/evidence, learn/learning; research submits jobs" if writer_ok else "writer table/role conflict")

fallback_positive = re.findall(r"(?im)^.*(?:fallback if|fallback is permitted|single-file profile applies|single file is allowed).*$", active_text)
record("No operative single-file fallback", not fallback_positive, "; ".join(fallback_positive[:3]) or "no active fallback clause")

hard_20ms = [
    line for line in active_text.splitlines()
    if re.search(r"(?:20\s*ms|20ms).*(?:hard cap|hard guarantee|guaranteed)", line, re.I)
    and not re.search(r"\bno hard\b|\bnot a hard\b|\bguarantee is not\b", line, re.I)
]
record("No unsupported hard 20 ms wall-clock guarantee", not hard_20ms, "; ".join(hard_20ms[:3]) or "no active hard 20 ms claim")

breach = active_text[active_text.find("#### 6.10.5") : active_text.find("#### 6.10.6")]
policy_ok = all(x in breach for x in ["above any statistical allowance", "Immediately suspend", "above 2×", "critical incident"])
policy_ok = policy_ok and not re.search(r"5% of trades|rolling 50.trade", active_text, re.I)
record("One statistical cost-breach policy; no rolling threshold conflict", bool(policy_ok),
       "suspend above 1×; above 2× escalates; no rolling allowance" if policy_ok else "policy wording conflict or missing")

backup_text = active_text[active_text.find("### 5.8 Backup") : active_text.find("## 9.")]
backup_ok = "canonical_payload_bytes" in backup_text and "HMAC-SHA-256" in backup_text and "active-generation pointer" in backup_text
backup_ok = backup_ok and "three separate file renames atomically" not in backup_text
record("Backup manifest hashing and single-pointer publication are defined", bool(backup_ok),
       "external canonical payload, HMAC and one pointer" if backup_ok else "missing or contradictory backup publication detail")

matrix = matrix_path
matrix_text = matrix.read_text(errors="replace") if matrix.is_file() else ""
test_rows = [line for line in matrix_text.splitlines() if line.startswith("| ") and re.match(r"\| (?:COST|STAT|WRITER|BACKUP|DOC)-", line)]
not_executed = [line for line in test_rows if "[REQUIRED — NOT EXECUTED]" not in line]
record("Every future architecture test is marked NOT EXECUTED", bool(test_rows) and not not_executed,
       f"{len(test_rows)} tests; {len(not_executed)} missing status")

package_required = [
    PACKAGE / "A_review_summary/REVISION_4_2_FINAL_HANDOVER_REPORT.md",
    PACKAGE / "A_review_summary/REVISION_4_2_INITIAL_AUDIT.md",
    PACKAGE / "A_review_summary/FIVE_FINDING_TRACEABILITY.md",
    PACKAGE / "A_review_summary/REVIEW_DECISIONS_REQUIRED.md",
    PACKAGE / "B_source_documents/part1.md",
    PACKAGE / "B_source_documents/part2.md",
    PACKAGE / "B_source_documents/part3.md",
    PACKAGE / "B_source_documents/ARCHITECTURE.md",
    PACKAGE / "B_source_documents/DATABASE_SCHEMA.md",
    PACKAGE / "B_source_documents/CAPITAL_PROTECTION.md",
    PACKAGE / "B_source_documents/PHASE_2_3_BLOCKERS.md",
    PACKAGE / "C_code_test_evidence/TEST_REPORT.md",
    PACKAGE / "C_code_test_evidence/TEST_OUTPUT.txt",
    PACKAGE / "D_verification/build.py",
    PACKAGE / "D_verification/documentation_audit.py",
    PACKAGE / "D_verification/APEX-PD-001-StageA-rev4.2.html",
    PACKAGE / "E_reviewer_instructions/REVIEWER_INSTRUCTIONS.md",
    PACKAGE / "E_reviewer_instructions/FUTURE_ARCHITECTURE_TEST_MATRIX.md",
    PACKAGE / "GPT_REVIEW_MANIFEST.md",
    PACKAGE / "SHA256SUMS.txt",
]
missing_package = [str(p.relative_to(ROOT)) for p in package_required if not p.is_file()]
record("Required review package inventory is complete", not missing_package, ", ".join(missing_package) or "all required files present")

reviewer_text = reviewer.read_text(errors="replace") if reviewer.is_file() else ""
instruction_refs = re.findall(r"`((?:A_review_summary|B_source_documents|C_code_test_evidence|D_verification|E_reviewer_instructions)/[^`]+)`", reviewer_text)
unresolved_refs = [ref for ref in instruction_refs if not ((PACKAGE / ref).is_file() or (PACKAGE / ref).is_dir())]
record("Reviewer package file references resolve", bool(instruction_refs) and not unresolved_refs,
       f"{len(instruction_refs)} references; unresolved={unresolved_refs}")

manifest = PACKAGE / "SHA256SUMS.txt"
hash_errors = []
if manifest.is_file():
    for line in manifest.read_text(errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            digest, rel = line.split("  ", 1)
            target = PACKAGE / rel
            if not target.is_file() or sha256(target) != digest:
                hash_errors.append(rel)
        except ValueError:
            hash_errors.append(f"malformed: {line}")
record("Package-relative SHA256SUMS entries exist and verify", manifest.is_file() and not hash_errors,
       f"{sum(1 for x in manifest.read_text().splitlines() if x.strip()) if manifest.is_file() else 0} entries; errors={hash_errors}")

obsolete_current = []
for p in [PACKAGE / "D_verification/APEX-PD-001-StageA-rev4.2.html", reviewer]:
    if p.exists() and re.search(r"Revision 3 or 4\s*(?:is|as) the current|current revision is Revision 3|current document revision: Revision 4\.1", p.read_text(errors="replace"), re.I):
        obsolete_current.append(str(p.relative_to(ROOT)))
record("No obsolete Revision 3/4 artifact is presented as current", not obsolete_current,
       ", ".join(obsolete_current) or "current package names Revision 4.2")

failed = [c for c in checks if not c[1]]
for name, ok, detail in checks:
    print(f"{'PASS' if ok else 'FAIL'} | {name} | {detail}")
print(f"RESULT: {'PASS' if not failed else 'FAIL'} — {len(checks)-len(failed)}/{len(checks)} checks passed")
sys.exit(1 if failed else 0)
