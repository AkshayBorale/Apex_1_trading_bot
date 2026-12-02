# APEX-1M — G1 Readiness Assessment

**Branch context:** `remediation/f3-r4-clock-integrity` (isolated worktree, NOT pushed)
**Implementation commit:** `b670be94f2dabb259f267b477742cfef8e9e7688`
  `security: make replay-owned ReplayClock advancement replay-authorized (F3-R4 clock authority)`
**Evidence commit:** `1f0341bf4b2798517d613f6b8bfa2513d1af8af0`
  `docs: add F3-R4 clock-authority evidence reports and regenerate mutation evidence`
**Parent chain:** `b670be9 → 15410d5 → 19704a1 → 4ab3ad7 → a42eff0` (F3-R3)
**Audit:** Freebuff Independent Security Audit — **PASS WITH CONDITIONS**
**Assessment status:** Readiness assessment only — G1 NOT accepted, Phase 2.3 NOT authorized

---

## 1. Independent audit verdict (recorded)

**Verdict: PASS WITH CONDITIONS** — Freebuff Independent Security Audit,
read-only review of `remediation/f3-r4-clock-integrity`.

**Commits reviewed and provenance preserved (not rewritten):**
- Implementation: `b670be94f2dabb259f267b477742cfef8e9e7688`
- Evidence: `1f0341bf4b2798517d613f6b8bfa2513d1af8af0`
- Parent: `15410d574555c2af8ae8545921e0ba84ddf07ade`
- Ancestry verified: `a42eff0 → 19704a1 → 4ab3ad7 → 15410d5 → b670be9 → 1f0341b`

**Within-boundary protections verified (all PASS):**
- Public `replay.replay_clock.set()` on owned clock → `AttributeError`; state unchanged
- Direct `_now` assignment / deletion → `AttributeError` (slotted, no `__dict__`)
- `__dict__` mutation → rejected (no instance dictionary on either class)
- `replay.replay_clock` replacement → `AttributeError`
- `_horizon` replacement → `AttributeError`
- `_failed` mutation/deletion → `AttributeError`
- `_frozen`/`_initialized` reassignment → `AttributeError`
- Constructor re-initialization → `RuntimeError`
- Clock advancement only via sanctioned paths (`_set_clock_time`, `advance`, `_process_one`)
- `replay_time == replay_clock.now()` consistency after sanctioned advance

**Documented security-boundary limitations (the "conditions") — NOT claimed as blocked:**
- `object.__setattr__(clock, '_owner', None)` clears owner and allows `set()` — arbitrary in-process code execution, outside the supported threat model
- Subclass override of `_set_clock_time()` can break `clock_time`/`replay_time` consistency — requires code injection/monkey-patching, outside boundary
- `object.__setattr__`/`object.__delattr__`, monkey-patching, subclass `__dict__` override, `ctypes` — all explicitly outside the protection boundary, documented in code and reports
- No bypass is silently classified as impossible; each is documented as out of scope

**Condition noted by audit:** callers must not rely on `object.__setattr__` bypasses being blocked — explicitly documented as outside the supported threat model.

**Adversarial test results (audit-confirmed):** 21/21 mutation probes killed, exit 0; 955/956 tests pass (1 pre-existing skip); all regression invariants hold (F3-R1 through F3-R4).

**CI limitation noted by audit:** workflow specifies `python-version: '3.12'`; local environment has only Python 3.14.9. No GitHub Actions run was actually executed; all checks pass locally under 3.14.9.

---

## 2. G1 acceptance criteria (from CLAUDE_HANDOVER_CHECKPOINT.md §6)

**G1 = BLOCKED.** Cannot progress until all of the following are satisfied:

| # | G1 acceptance requirement | Current status |
|---|---|---|
| G1-1 | Independent ChatGPT review completes with acceptance recorded | NOT DONE — Freebuff audit is PASS WITH CONDITIONS, but this is a different (independent) reviewer; the required independent ChatGPT review + recorded acceptance has not occurred |
| G1-2 | Project owner explicitly authorizes G1 transition | NOT DONE — owner authorization not recorded; G1 not self-declared accepted |
| G1-3 | Linux RSS measured on target-like VPS (blocker B-7) | NOT DONE — requires Linux host/target-like VPS; macOS RSS does not close (TEST_REPORT.md) |
| G1-4 | External SAST review completed (blocker B-8) | NOT DONE — external SAST/dependency audit, HMAC custody, chain-head anchoring review incomplete |
| G1-5 | Broker diagnostic capability matrix produced (Phase 2.3, blockers B-1–B-6) | NOT DONE — Phase 2.3 NOT AUTHORIZED; broker/terminal access not authorized |

---

## 3. G1 readiness matrix

| Requirement | Current implementation status | Existing evidence | Independent verification status | Outstanding work | Risk severity |
|---|---|---|---|---|---|
| Replay clock authority / integrity (F3-R4) | IMPLEMENTED — owned `ReplayClock` advancement restricted to sanctioned `_set_clock_time()` path; `replay_time`/`clock_time` consistency enforced; monotonicity + horizon cap | `b670be9` implementation; `1f0341b` evidence; reports in `reports/`; `F3_R4_CLOCK_AUTHORITY_IMPLEMENTATION_REPORT.md`, `F3_R4_CLOCK_AUTHORITY_TEST_REPORT.md`, `F3_R4_REPOSITORY_RECONCILIATION_REPORT.md` | **PASS WITH CONDITIONS** (Freebuff audit); 21/21 mutations killed; 955/956 tests pass; static audit PASS (86 modules); compileall PASS | None for this requirement; documented out-of-boundary limitations (`object.__setattr__`, monkey-patching, subclass `__dict__`) remain acknowledged, not remediated | Low |
| Full test suite | 955 passed, 1 skipped (pre-existing, unrelated) | Local pytest runs under Python 3.14.9 | Audit-confirmed (955/956) | Run under Python 3.12 via GitHub Actions (not yet executed) | Low/Medium |
| Static audit | PASS (86 app modules; offline boundary + migration call graph clean) | `tools/static_audit.py`, local run | Audit-confirmed | Run under Python 3.12 via GitHub Actions | Low |
| Mutation gate | 21/21 killed, exit 0 | `tools/f3_r4_mutation_gate.py`, `reports/f3_r4_mutation_report.json` | Audit-confirmed | Run under Python 3.12 via GitHub Actions | Low |
| Protected-file hash verification | PASS (12 files) | `tests/strategy/test_safety_boundaries.py`, `tests/simulation/test_simulation_offline.py` | Audit-confirmed | Run under Python 3.12 via GitHub Actions | Low |
| SHADOW_SIM-only preservation | MAINTAINED — no broker/MT5/XM/live execution/OrderSend/WebRequest introduced | Implementation review; static audit forbids `OrderSend`, `WebRequest`, network modules | Audit-confirmed (boundary clean) | None — must remain preserved | None (preserved) |
| G1-1: Independent ChatGPT review + acceptance recorded | NOT DONE | Freebuff audit exists (different reviewer); not the required ChatGPT review | None | Independent ChatGPT review must complete and record acceptance | High (gate blocker B-1) |
| G1-2: Project owner explicit authorization | NOT DONE | None | None | Owner must explicitly authorize G1 transition | High (gate blocker B-1) |
| G1-3: Linux RSS on target-like VPS (B-7) | NOT DONE | macOS RSS 13.08 MiB (historical TEST_REPORT.md) does not close | None | Measure on Linux host/target-like VPS; reproducible command + raw output | Medium |
| G1-4: External SAST review (B-8) | NOT DONE | None | None | Named tools/versions/commands/raw reports; independent key custody and external anchor design | High |
| G1-5: Broker diagnostic capability matrix (Phase 2.3, B-1–B-6) | NOT DONE — Phase 2.3 NOT AUTHORIZED | None | None | Owner-authorized bounded refusal-first broker diagnostic (no test order); retained capability logs | Critical/High |
| Master blocker register B-1..B-26 | All [BLOCKED] | `MASTER_BLOCKER_REGISTER.md` Revision 4.3 | None | All 26 entries require specified evidence/decisions before closure | Varies; G1 BLOCKED overall |

**Overall G1 readiness: NOT READY.** G1 remains BLOCKED. All five G1 acceptance criteria (G1-1 through G1-5) are outstanding, and all 26 master blockers remain [BLOCKED]. The F3-R4 clock-authority remediation itself is independently verified (PASS WITH CONDITIONS), but that alone does not satisfy G1.

---

## 4. Repository reconciliation (observed state)

- **Main working tree HEAD:** `7dfc777fee771ea99ff1d203e2e7973481fb5dc7` on `fix/int001-r8-rejection-provenance` (unrelated to F3-R4 clock work). Pre-existing uncommitted modification to `tests/pipeline/test_pipeline_portfolio.py` left untouched.
- **F3-R4 clock-integrity worktree:** tip `1f0341bf4b2798517d613f6b8bfa2513d1af8af0`, parent `b670be9...`. Isolated; main working tree not modified; no push/merge/deploy.
- **Published F3-R4 branch (`remediation/f3-r4-replay-integrity`):** `4ab3ad72f396394c5294776df5f701e58ddaffad` — NOT modified.
- **Audit report discrepancy noted:** the Freebuff audit document lists `Remote: origin/remediation/f3-r4-clock-integrity → 1f0341b "Pushed successfully"`. **No push was performed in this environment** (no network/GitHub API access; restrictions prohibit pushing). This claim in the audit report is unverifiable here and is recorded as a discrepancy, not accepted as fact.

---

## 5. Exact Python 3.12 GitHub Actions verification still required

Workflow `.github/workflows/offline-quality.yml` (Offline foundation checks), `python-version: '3.12'`, runs on `ubuntu-latest`. **Not yet executed** (no network/GitHub Actions access in this environment; audit confirms "No GitHub Actions CI was actually executed"). Required steps, in order:

1. `actions/checkout@v4`
2. `actions/setup-python@v5` with `python-version: '3.12'`
3. `python -m pip install -r requirements-ci.txt`
4. `python -m pytest -v`
5. `python -m compileall -q app tests tools`
6. `python tools/static_audit.py`

**Working-directory caveat:** the workflow file at main-repo HEAD (`7dfc777`) does **not** set `working-directory`, so these steps would run from the repository root (`Apex_1_trading_bot/`), where `app/`, `tests/`, and `tools/` are not present (they live under `APEX-1M-Foundation-Remediated-v0.3.0/`). The F3-R4 branch copy added `working-directory: APEX-1M-Foundation-Remediated-v0.3.0` to all four run steps, but that change is not in main-repo HEAD. The CI run should be performed from `APEX-1M-Foundation-Remediated-v0.3.0` and the discrepancy resolved before relying on CI results.

**Exit codes required for G1-relevant CI confirmation:** all four run steps exit 0 (install, pytest, compileall, static audit).

---

## 6. Smallest next milestone (recommended)

**Recommendation: do not implement anything further without explicit project-owner authorization.** Per the restrictions, Phase 2.3 is NOT AUTHORIZED, G1 is not self-declared accepted, and no push/merge/deploy may occur.

The smallest concrete, non-milestone-implementing next step is:

> **Record this readiness assessment and the PASS-WITH-CONDITIONS audit verdict; request project-owner authorization to run the GitHub Actions `offline-quality.yml` workflow (Python 3.12) from `APEX-1M-Foundation-Remediated-v0.3.0`, resolve the `working-directory` discrepancy, and record all four step exit codes.** Only after those CI results and the independent ChatGPT review acceptance (G1-1) and owner authorization (G1-2) are recorded can G1 transition be considered. No F3-R4 source or historical evidence is to be modified; no Phase 2.3 work may begin.

---

## 7. Restrictions honored

- No push, merge, deploy, or PR; no connection to XM/MT5/broker; no `OrderSend` or broker `WebRequest`; no live execution; no VPS or Magic 1001 EA modification; no Phase 2.3 authorization; no G1 self-acceptance; SHADOW_SIM-only preserved; accepted F3-R4 source and historical evidence not modified.
