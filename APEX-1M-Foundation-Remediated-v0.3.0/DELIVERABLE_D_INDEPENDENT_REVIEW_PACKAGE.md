> **Historical document.** Original report preserved. Its old blocker counts and Rev 3 HTML references are superseded; use `GPT_INDEPENDENT_REVIEW_PACKAGE/` and its Revision 4.3 manifest.

# APEX-1M Independent Review Package — Deliverable D

**Project:** APEX-1M Foundation (Adaptive Multi-Asset Scalping / Shadow Simulation Foundation)  
**Version:** v0.4.0 (Offline Release Candidate)  
**Documentation:** Revision 4 (cost normalization, writer ownership, recoverable projections)  
**Date:** 2026-11-24  
**Prepared for:** Independent ChatGPT Review  
**Status:** G1 GATE BLOCKED — This package submitted for review; no gate progression without explicit project owner authorization

---

## Package Contents Index

| # | Artifact | File / Location | Status |
|---|----------|-----------------|--------|
| 1 | **Handover Assessment (Deliverable A)** | `DELIVERABLE_A_HANDOVER_ASSESSMENT.md` | ✅ Complete |
| 2 | **Technical Resolutions (Deliverable B)** | *Not required — all 5 Revision 3 findings resolved in Revision 4 source* | ⚠️ N/A |
| 3 | **Revised Documentation (Deliverable C)** | `/deliverables/stage-a/src/part1.md`, `part2.md`, `part3.md` | ✅ Complete (Rev 4) |
| 4 | **Rendered Revision 4 HTML** | `/deliverables/stage-a/APEX-PD-001-StageA-rev3.html` | ✅ Built |
| 5 | **v0.4.0 Remediation Report** | `REMEDIATION_REPORT_V040.md` | ✅ 9 audit findings closed |
| 6 | **Test Report** | `TEST_REPORT.md` | ✅ 247 passed, static audit pass |
| 7 | **Test Verbose Output** | `TEST_OUTPUT.txt` | ✅ 255 lines |
| 8 | **Database Schema & Migration Record** | `DATABASE_SCHEMA.md` | ✅ Schema v8 |
| 9 | **Phase 2.3 Blockers** | `PHASE_2_3_BLOCKERS.md` | ✅ 8 blockers documented |
| 10 | **Capital Protection Invariants** | `CAPITAL_PROTECTION.md` | ✅ 14 hard-coded invariants |
| 11 | **SHA256 Checksums** | `SHA256SUMS.txt` | ✅ All source files |
| 12 | **Requirements** | `requirements.txt`, `requirements-ci.txt` | ✅ pytest only |

---

## Executive Summary for Reviewer

### What This Is
- An **offline foundation** for a shadow-simulation trading system (APEX-1M)
- **No execution layer** — approvals are logged, never sent
- **SHADOW_SIM only** — `REAL` account mode structurally rejected
- **No broker connection** — no MT5, XM, WebRequest, network client, VPS/SSH/Wine
- **Capital protection invariants frozen** — 14 non-overridable limits (0.5%/trade, 2% daily, 1 position, 5 trades/day, 3-loss/30min cooldown, 20% spread guard, mandatory SL/TP, no martingale)

### What Changed in v0.4.0 / Revision 4
- **9 confirmed audit findings from v0.3.0 closed** (P1-1 through P2-7) — see `REMEDIATION_REPORT_V040.md`
- **5 Revision 3 review findings resolved** in Revision 4 documentation — see `DELIVERABLE_A_HANDOVER_ASSESSMENT.md` §2
- **Schema migrated to v8** — rollover archive (`daily_risk_state_history`), logical-trade entry provenance
- **New protected constants** — `MAX_FORWARD_DATE_SKIP_DAYS=7`, `MAX_DAY_START_EQUITY_DEVIATION_RATIO=0.50`, `UNRESOLVED_DEAL_MAX_AGE_SECONDS=900.0`
- **247 tests pass** (219 pre-existing + 28 new regression tests), static audit clean, syntax OK

### What Remains Unproven (Phase 2.3 Blockers)
| Blocker | Description |
|---------|-------------|
| **B-1** | Broker execution semantics (cost/reject/slippage/partial-close) unproven — no XM Demo diagnostic run |
| **B-2** | Atomic account/position/symbol capture with broker epoch timestamps unproven |
| **B-3** | Real XAU/BTC/ETH symbol metadata (suffixes, contract/tick, stop rules, volume grids) unverified |
| **B-4** | Commission/swap/fee/slippage units & signs against broker deal samples unverified |
| **B-5** | Trusted restart reconciliation evidence authenticity unverified |
| **B-6** | Account-wide equity drawdown / netting/hedging behavior unverified |
| **B-7** | **Linux RSS unmeasured** for v0.4.0 (macOS-only: 13.08 MiB) |
| **B-8** | External SAST/lint/type review incomplete (Ruff, mypy, Bandit, pip-audit, Semgrep unavailable) |
| **B-9** | HMAC key custody & audit-chain anchoring model not independently verified |
| **B-10** | G1 gate BLOCKED — no independent review acceptance, no owner authorization |

### Critical Design Decisions (Owner-Confirmed)
All 22 decisions (D-1 through D-22) from `part1.md` §14–15 are confirmed and frozen. Key ones:
- D-1: SHADOW_SIM only, no REAL mode
- D-7: 14 capital-protection invariants frozen
- D-10: SQLite WAL + synchronous=FULL + FK + bounded cache on every connection
- D-11: Three-database writer ownership (core/evidence/learning)
- D-21: Phase 2.3 blockers acknowledged — no progression without owner
- D-22: Independent review (ChatGPT) required before G1

---

## Quick Reference: Revision 3 Findings → Revision 4 Resolutions

| Finding | Revision 3 Issue | Revision 4 Resolution (Location) |
|---------|------------------|----------------------------------|
| **F-1** | Broker execution semantics unproven — cost/reject/slippage/partial-close models not grounded in XM evidence | §7 cost evidence collection plan, §6.3 rejection taxonomy, §4.2 partial-close model, §6.10 cost normalization pipeline |
| **F-2** | Holdout/future-split sufficiency unknown — walk-forward provenance not demonstrated | §9.3 walk-forward provenance design, §9.4 holdout integrity rules, §9.5 multi-asset correlation |
| **F-3** | Cost evidence not yet collected — spread/commission/swap/fee/slippage units and signs unverified | §7.1–7.5 evidence specifications, §7.6 reconciliation rules, §6.10.1–6.10.4 account-currency normalization |
| **F-4** | Writer ownership enforcement unproven on target host — SQLite WAL/foreign-keys/PRAGMA durability on Linux VPS untested | §6.4 writer ownership matrix, §6.5 durability verification plan, §5.1.1 OS lock + ownership canary per DB |
| **F-5** | Strategy research robustness gaps — regime detection, parameter stability, multi-asset correlation not fully specified | §9.1 regime detection, §9.2 parameter stability, §9.5 multi-asset correlation, §9.3 walk-forward provenance |

> **Note:** These resolutions are **design specifications** in Revision 4 documentation, tagged `[DESIGN]` or `[ASSUMPTION]`. No implementation has been performed. Verification against broker reality requires Phase 2.3 (blocked pending this review + owner authorization).

---

## Verification Evidence (Reproducible on This Host)

```bash
# Syntax check
python3 -m compileall -q app tests tools     # -> OK

# Static audit
python3 tools/static_audit.py                # -> STATIC AUDIT: PASS (6 app modules parsed)

# Full test suite
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -v
# -> 247 passed in 1.74s

# Render Revision 4 HTML
cd deliverables/stage-a && python3 build.py
# -> wrote APEX-PD-001-StageA-rev3.html (171224 bytes, 1379 source lines)
```

---

## Files Requiring Reviewer Attention

### Must Read (Core Design)
1. **`deliverables/stage-a/src/part2.md`** — Main design document (Revision 4), §0–8
   - §0: Change summary (what the review changed)
   - §1: Implementation-readiness assessment
   - §2: Architecture dependency status
   - §3: Component architecture
   - §4: Data-flow diagram
   - §5: Database and learning-memory design
   - §6: XM Demo read-only adapter design
   - §7: Cost evidence collection plan
   - §8: Strategy lifecycle design

2. **`deliverables/stage-a/src/part3.md`** — Continuation, §4–8
   - §4: Data-flow failure paths, verification boundary
   - §5: Database & learning-memory detail (Memories A–E, retention, restart, write budgets, risk isolation, backup/recovery, audit authority, decision latency)
   - §6: XM Demo adapter cost bounds, breach rules
   - §7: Strategy lifecycle design
   - §8: Virtual execution realism

3. **`deliverables/stage-a/src/part1.md`** — Strategy research & blockers, §9–15
   - §9: Strategy research robustness
   - §10: Dashboard wireframe
   - §11: Report export specification
   - §12: Security and test plan
   - §13: Stage-by-stage implementation estimate
   - §14: Blockers and decisions (B-1–B-18, D-1–D-22)
   - §15: Unresolved blockers

### Must Read (Code Baseline Verification)
4. **`REMEDIATION_REPORT_V040.md`** — v0.4.0 fixes for 9 audit findings (P1-1 through P2-7)
5. **`TEST_REPORT.md`** — 247 tests, static audit, syntax, RSS measurements
6. **`DATABASE_SCHEMA.md`** — Schema v8, migration history, table accounting
7. **`PHASE_2_3_BLOCKERS.md`** — 8 blockers requiring broker integration
8. **`CAPITAL_PROTECTION.md`** — 14 hard-coded invariants table

### Supporting Evidence
9. **`TEST_OUTPUT.txt`** — Full verbose pytest output (255 lines)
10. **`SHA256SUMS.txt`** — Checksums for all source files
11. **`DELIVERABLE_A_HANDOVER_ASSESSMENT.md`** — This assessment identifying actual files, missing artifacts, unverifiable claims

---

## Reviewer Instructions

### What to Verify
1. **Design consistency** — Do Revision 4 documents (§0–8 across three parts) coherently resolve the five Revision 3 findings?
2. **Traceability** — Does each `[DESIGN]` claim in Revision 4 map to a specific section/table?
3. **Safety boundaries** — Are all 10 mandatory boundaries + 14 capital-protection invariants preserved and unchanged?
4. **Test coverage** — Do the 28 new regression tests in `tests/test_v040_remediation_regressions.py` adequately cover the 9 audit findings?
5. **Schema integrity** — Is migration v1→v8 ordered, transactional, rollback-safe with user data preserved?
6. **Blocker acknowledgment** — Are Phase 2.3 blockers honestly stated as design-only, not implementation-ready?

### What NOT to Expect
- ❌ No broker diagnostic results (Phase 2.3 not started)
- ❌ No Linux RSS measurement (host unavailable)
- ❌ No external SAST results (tools unavailable)
- ❌ No implementation code (documentation-only work)
- ❌ No G1 gate approval (BLOCKED pending this review + owner auth)

### Acceptance Criteria for This Review
The reviewer should confirm:
- [ ] Revision 4 documentation addresses all five Revision 3 findings with specific section references
- [ ] v0.4.0 code baseline passes all 247 tests, static audit, syntax check
- [ ] All 10 safety boundaries and 14 capital-protection invariants are preserved
- [ ] Phase 2.3 blockers are explicitly acknowledged and not papered over
- [ ] G1 gate remains correctly BLOCKED in all documents
- [ ] No implementation claims are made — all `[DESIGN]`/`[ASSUMPTION]` tags are honest

### Expected Reviewer Output
Please provide:
1. **Acceptance / Rejection** of Revision 4 as a design baseline for Phase 2.3
2. **Specific concerns** (if any) with section references
3. **Conditions** (if any) for conditional acceptance
4. **Explicit statement** that no implementation is authorized by this review

---

## Project Owner Authorization Required

> **This package does not authorize implementation, gate progression, or broker connection.**
>
> After independent review acceptance, the **project owner must explicitly authorize** any G1 gate transition. Per the handover rules: *"Only the project owner can authorize gate transitions."*

**Project Owner:** [Awaiting explicit authorization]  
**Date:** [Awaiting owner decision]  
**Independent Reviewer:** [ChatGPT — pending review]  
**Review Date:** [Pending]

---

## Appendix: Quick File Access Commands

```bash
# View all package files
ls -la /Users/akshayborale/Documents/APEX-1M-Foundation-Remediated-v0.3.0/*.md
ls -la /Users/akshayborale/Documents/APEX-1M-Foundation-Remediated-v0.3.0/deliverables/stage-a/src/

# Run verification suite
cd /Users/akshayborale/Documents/APEX-1M-Foundation-Remediated-v0.3.0
python3 -m compileall -q app tests tools
python3 tools/static_audit.py
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -v

# View rendered Revision 4
open /Users/akshayborale/Documents/APEX-1M-Foundation-Remediated-v0.3.0/deliverables/stage-a/APEX-PD-001-StageA-rev3.html
```

---

**End of Independent Review Package**  
**Prepared by:** Primary Engineering & Documentation Owner  
**Date:** 2026-11-24  
**Classification:** OFFLINE FOUNDATION — NO BROKER INTEGRATION — G1 BLOCKED
