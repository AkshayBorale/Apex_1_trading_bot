<!-- HISTORICAL: Historical handover checkpoint; not current status or authorization. -->

# APEX-1M Progress Checkpoint — CLAUDE_HANDOVER_CHECKPOINT.md

**Date:** 2026-11-24  
**Project Version:** v0.4.0 (Offline Release Candidate)  
**Document Revision:** Revision 4 (dated 2026-11-24)  
**Working Directory:** `/Users/akshayborale/Documents/APEX-1M-Foundation-Remediated-v0.3.0`  
**G1 Gate Status:** **BLOCKED** — pending independent ChatGPT review + project owner authorization

---

## 1. Files Already Inspected & Key Findings

| File | Status | Key Finding |
|------|--------|-------------|
| `part1.md` | Revision 4 | §9–15: Strategy research, dashboard, report export, security/test plan, stage estimates, blockers B-1–B-18, decisions D-1–D-22, unresolved blockers |
| `part2.md` | Revision 4 | §0–8: Change summary (all 5 F findings "Resolved in v4"), architecture, data-flow, DB design, XM Demo adapter, cost normalization §6.10 |
| `part3.md` | Revision 4 | §4–8 cont.: Failure paths, Memories A–E, restart, write budgets, risk isolation, backup/recovery, strategy lifecycle, virtual execution |
| `GPT_REVIEW_MANIFEST.md` | Complete | 28-file inventory with SHA-256, verification results (247 tests pass, static audit pass, syntax OK) |
| `GPT_INDEPENDENT_REVIEW_PACKAGE/` | Assembled | 5 categories: A_review_summary, B_source_documents, C_code_test_evidence, D_verification, E_reviewer_instructions |
| `DELIVERABLE_A_HANDOVER_ASSESSMENT.md` | Complete | Identifies: Revision 3 source IS Revision 4; Deliverable B not needed; 10 missing artifacts; 9 unverifiable claims |
| `DELIVERABLE_D_INDEPENDENT_REVIEW_PACKAGE.md` | Complete | Executive summary, package index, acceptance criteria, reviewer instructions |
| `REMEDIATION_REPORT_V040.md` | Complete | 9 audit findings closed (P1-1 through P2-7) |
| `TEST_REPORT.md` | Complete | 247 passed, static audit pass, syntax OK, macOS RSS 13.08 MiB |
| `PHASE_2_3_BLOCKERS.md` | Complete | 8 blockers (B-1–B-8) requiring broker integration |
| `DATABASE_SCHEMA.md` | Complete | Schema v8, migration v1→v8 |
| `CAPITAL_PROTECTION.md` | Complete | 14 hard-coded invariants table |

---

## 2. Revision 4.1 Corrections Still Pending (5 Critical Findings)

| # | Finding | Target Location | Required Correction |
|---|---------|----------------|---------------------|
| 1 | Cost normalization pipeline | `part2.md` §6.10 | Rewrite with two-stage calculation, K factor definition, worked examples (XAUUSD/BTC/ETH), fail-closed behavior |
| 2 | Breach policy | `part2.md` §6.10.4–6.10.6 | Contractual vs statistical split, single decision table, immediate suspension on contractual breach |
| 3 | Writer ownership | `part3.md` §5.1.1 | Authoritative process topology, OS-level enforcement, exclusive lock protocol per DB |
| 4 | Single-file fallback removal | `part3.md` §5.1, §5.5, etc. | Remove all single-file fallback references; replace 20ms guarantee with measured latency objectives |
| 5 | Backup/recovery protocol | `part3.md` §5.8 | Fenced epoch protocol, generation markers, deterministic replay, projection digest |

**Plus:** Blocker numbering reconciliation (B-1–B-18), explicit status labels on all claims, metadata update to "Revision 4.1", HTML filename must include "rev4.1"

---

## 3. Changes Already Made / Files Modified

| File | Change |
|------|--------|
| `GPT_INDEPENDENT_REVIEW_PACKAGE/` | Assembled complete folder structure with all 5 categories |
| `GPT_REVIEW_MANIFEST.md` | Created with 28-file inventory, SHA-256 checksums, verification results |
| `DELIVERABLE_A_HANDOVER_ASSESSMENT.md` | Written — identifies actual files, missing artifacts, unverifiable claims, blockers |
| `DELIVERABLE_D_INDEPENDENT_REVIEW_PACKAGE.md` | Written — executive summary, package index, acceptance criteria |
| `REVIEWER_INSTRUCTIONS.md` | Written — independent reviewer guidance |
| `TEST_REPORT.md` | Verified 247 tests pass (pytest with `--ignore=GPT_INDEPENDENT_REVIEW_PACKAGE`) |
| `SHA256SUMS.txt` | Created for all source files |

**No v0.4.0 code modified** — documentation-only work per mandate.

---

## 4. Next Exact Steps (for fresh session)

1. **Apply Finding 1 correction** — Rewrite `part2.md` §6.10 cost normalization with two-stage pipeline, K factor, worked examples
2. **Apply Finding 2 correction** — Rewrite `part2.md` §6.10.4–6.10.6 breach policy with contractual/statistical split
3. **Apply Finding 3 correction** — Rewrite `part3.md` §5.1.1 writer ownership with authoritative topology
4. **Apply Finding 4 correction** — Remove single-file fallback refs across `part3.md` §5.1, §5.5; replace latency guarantee
5. **Apply Finding 5 correction** — Rewrite `part3.md` §5.8 backup/recovery with fenced epoch protocol
6. **Reconcile blockers** — One authoritative register B-1 through B-18
7. **Apply status labels** — `[IMPLEMENTED]/[TESTED]/[DESIGN]/[ASSUMPTION]/[REQUIRED — NOT EXECUTED]/[UNVERIFIED]/[BLOCKED]`
8. **Update metadata** — All titles, headers, cross-refs to "Revision 4.1"
9. **Re-run verification** — `compileall`, `static_audit`, `pytest`, `build.py` on unchanged v0.4.0 code
10. **Build Revision 4.1 HTML** — Filename must include "rev4.1" (e.g., `APEX-PD-001-StageA-rev4.1.html`)
11. **Generate PDF** — Inspect all pages
12. **Create proper GPT_REVIEW_MANIFEST.md** — Package-relative checksums
13. **Prepare final GPT_INDEPENDENT_REVIEW_PACKAGE/** — Complete folder structure
14. **Verify archive integrity** — Produce final handover report with 14 required items

---

## 5. Safety Boundaries & Invariants (MUST PRESERVE)

**10 Mandatory Safety Boundaries:**
1. SHADOW_SIM only — `REAL` structurally blocked via `get_execution_mode()`
2. APEX Magic Number: 2002 (baseline EA uses 1001)
3. No `OrderSend`, `WebRequest`, or network calls
4. No MT5/XM adapter code
5. No VPS/SSH/Wine/terminal automation
6. No gold-agent / XM_Agent_Bridge (Magic 1001) changes
7. Capital-protection invariants frozen (14 items)
8. Test suite integrity — no deletions/skips/relaxations
9. Offline foundation — no execution layer
10. SQLite WAL + `synchronous=FULL` + FK + bounded cache on every connection

**14 Capital-Protection Invariants:**
- 0.5% risk per trade, 2% daily drawdown lock (account-wide + APEX-isolated)
- 1 position max, 5 trades/day max
- 3-loss / 30-min cooldown, 20% spread guard
- Mandatory SL/TP, no martingale, no grid, no averaging down
- Broker-date canonical YYYY-MM-DD (never local/UTC substitution)
- Three-database writer ownership (core/evidence/learning)

---

## 6. G1 Gate Status

**G1 = BLOCKED** — Cannot progress until:
- [ ] Independent ChatGPT review completes with acceptance recorded
- [ ] Project owner explicitly authorizes G1 transition
- [ ] Linux RSS measured on target-like VPS (blocker B-7)
- [ ] External SAST review completed (blocker B-8)
- [ ] Broker diagnostic capability matrix produced (Phase 2.3, blockers B-1–B-6)

---

**Checkpoint saved.** Ready for fresh session to execute Revision 4.1 corrections.