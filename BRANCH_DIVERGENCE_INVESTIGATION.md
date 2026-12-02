# APEX-1M — Branch Divergence & Integration Investigation

**Repository:** `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`
**Branch:** `fix/int001-r8-rejection-provenance` (HEAD `7dfc777`)
**Mode:** Read-only investigation. No commits, merges, rebases, cherry-picks, resets, or pushes performed.

---

## 1. Post-cleanup Git state

The redundant `.github/workflows/offline-quality.yml` was deleted (one authorized deletion). Only `.github/workflows/apex-offline-quality.yml` remains.

```
## fix/int001-r8-rejection-provenance
 M APEX-1M-Foundation-Remediated-v0.3.0/tests/pipeline/test_pipeline_portfolio.py
?? F3_R1_EXTERNAL_INDEPENDENT_SECURITY_AUDIT.md
?? F3_R2_EXTERNAL_INDEPENDENT_SECURITY_AUDIT.md
?? F3_R3_EXTERNAL_INDEPENDENT_SECURITY_AUDIT.md
?? F3_R4_CLOCK_AUTHORITY_INDEPENDENT_AUDIT.md
?? FINAL_PRE_PUBLICATION_RECONCILIATION.md
?? G1_READINESS_ASSESSMENT.md
```

- `git diff --stat`: 1 file, `test_pipeline_portfolio.py` (32 insertions, 24 deletions) — this is the **uncommitted working-tree change** (multi-symbol `run_portfolio` rewrite), NOT commit `7dfc777`.
- `git rev-list --left-right --count HEAD...origin/fix/int001-r8-rejection-provenance`: `1   54` → **1 local-only commit, 54 remote-only commits**.
- Remote `origin/HEAD` → `origin/main` (`29c17db`).

---

## 2. Branch divergence analysis

### 2.1 The single local-only commit: `7dfc777`

```
7dfc777 fix(int001): validate RiskApproval before registering in portfolio_approvals
```

Changes vs merge-base `f7173b9`:
| File | Change |
|---|---|
| `app/pipeline/orchestrator.py` | +9/−1 — adds `if isinstance(approval, RiskApproval):` guard before `portfolio_approvals[signal.signal_id] = approval`; invalid factory returns still passed to simulator but never registered |
| `tests/pipeline/test_portfolio_sequential_approval_issuance.py` | +70 — adds `test_invalid_factory_return_none_is_rejected_without_trade` |

### 2.2 The 54 remote-only commits (tip `cb4d87e`)

Remote tip: `cb4d87e fix(int001): validate RiskApproval before registering in portfolio_approvals`.

Notably, `cb4d87e` touches 15 files including `orchestrator.py` (+218/−92), `test_pipeline_orchestrator.py`, `test_pipeline_portfolio.py`, `test_pipeline_portfolio_verification.py`, `test_portfolio_sequential_approval_issuance.py`, plus CHANGELOG and INT001 report/design docs.

### 2.3 The critical finding: local `7dfc777` is REDUNDANT

Remote `cb4d87e` **already contains** everything local `7dfc777` adds:

| Element | Local `7dfc777` | Remote `cb4d87e` |
|---|---|---|
| `if isinstance(approval, RiskApproval):` guard in `orchestrator.py` | ✅ present | ✅ present |
| `portfolio_approvals[signal.signal_id] = approval` under guard | ✅ present | ✅ present |
| `test_invalid_factory_return_none_is_rejected_without_trade` | ✅ present | ✅ present (in remote test file) |

**Conclusion:** The local commit `7dfc777` is a duplicate/re-implementation of work already in remote `cb4d87e`. Replaying or cherry-picking `7dfc777` onto `cb4d87e` would:
- **Conflict**: both modify `orchestrator.py` (local adds 9-line guard; remote does a 218-line rework) and `test_portfolio_sequential_approval_issuance.py` (local +70; remote +184).
- **Add nothing**: remote already has the identical semantic fix.

### 2.4 Can local `7dfc777` be safely replayed on latest remote?

**No — not safely, and not usefully.**
- `7dfc777` is **not an ancestor** of `cb4d87e` (they diverged at merge-base `f7173b9`).
- Both modify `orchestrator.py` in the same logical area (approval registration). Remote's rework (218 lines) has already restructured this area; applying local's 9-line guard on top would either conflict or be a no-op (remote already has the guard).
- Since remote already contains the fix, there is **no semantic value** in replaying `7dfc777`.

### 2.5 Working-tree change (uncommitted)

`test_pipeline_portfolio.py` has an uncommitted multi-symbol `run_portfolio` rewrite (passes 4 tests). Remote `cb4d87e` **also** rewrote `test_pipeline_portfolio.py` (+68/−?, multi-symbol `run_portfolio` + `PipelineOrchestrator`). These are **different implementations** of the same idea → if the working-tree change is ever integrated, it would conflict with remote's version and must be resolved manually.

---

## 3. Recommended integration strategy (read-only; do not execute)

Per the restrictions, no merge, rebase, cherry-pick, or reset is performed. The recommendation is:

1. **Do NOT cherry-pick or replay local `7dfc777`.** It is redundant — remote `cb4d87e` already contains the `isinstance(approval, RiskApproval)` guard and the `test_invalid_factory_return_none` test. Replaying would only create conflicts.

2. **Do NOT fast-forward.** `fix/int001-r8-rejection-provenance` is diverged (1 ahead, 54 behind); a fast-forward is impossible.

3. **If integration is later authorized** (not now): create a fresh integration branch from `origin/fix/int001-r8-rejection-provenance` (`cb4d87e`), then:
   - Confirm remote already has the `isinstance(approval, RiskApproval)` guard (it does — verified).
   - Determine whether local `7dfc777` adds anything unique (it does not — verified redundant).
   - Decide the fate of the uncommitted `test_pipeline_portfolio.py` working-tree change separately: remote has its own multi-symbol version; the two implementations differ and would need manual reconciliation.
   - Resolve any conflicts manually on `orchestrator.py` and `test_portfolio_sequential_approval_issuance.py` if any unique local changes are deemed worth porting (none found).

4. **Do not push** `fix/int001-r8-rejection-provenance` (1 ahead, 54 behind — not a fast-forward; would require merge/rebase which is out of scope).

---

## 4. Existing CI workflow (`.github/workflows/apex-offline-quality.yml`)

Confirmed present at repository root (Nov 30, 9119 bytes). Key attributes:

| Attribute | Value |
|---|---|
| Path | `.github/workflows/apex-offline-quality.yml` (repo root — discovered by GitHub Actions) |
| Triggers | `push` to `feature/market-data-engine-v1.0.0` + path filters (`APEX-1M-Foundation-Remediated-v0.3.0/**`, `.github/workflows/**`); `pull_request` on same paths |
| Python version | `3.12` |
| `working-directory` | `APEX-1M-Foundation-Remediated-v0.3.0` (job-level `defaults.run`) — all steps run in the nested project |
| Steps | 1. `actions/checkout@v4`; 2. `actions/setup-python@v5` (3.12); 3. `pip install --disable-pip-version-check -r requirements-ci.txt`; 4. `python -m pytest -q tests`; 5. `pip install ... -r design/evidence-interface-v1.0.1/requirements.txt`; 6. evidence-interface suite (junitxml); 7. `python -m compileall -q app tests tools`; 8. `python tools/static_audit.py`; 9. evidence-interface static audit + mutation gate (`APEX_MUTATION_REPORT_PATH`) |
| Concurrency | `apex-offline-${{ github.ref }}`, cancel-in-progress |
| Timeout | 20 min (offline-tests), 15 min (release-candidate) |
| Nested paths confirmed present | `requirements-ci.txt`, `app/`, `tests/`, `tools/`, `tools/static_audit.py` — all exist |

**Assessment:** The pre-existing root workflow is complete and correctly configured — `working-directory` points at the nested project, Python 3.12 is used, and all four core checks (install/pytest/compileall/static-audit) are present (plus evidence-interface and mutation-gate bonus steps). **No new workflow is needed.** My earlier-created `.github/workflows/offline-quality.yml` (a redundant subset) has been deleted.

**Limitation:** `actionlint`/`yamllint`/`PyYAML` are not installed in this environment, so the workflow was not programmatically schema-validated. It uses standard GitHub Actions schema with consistent 2-space indentation.

---

## 4. F3-R4 report discrepancy (documented, not altered)

The audit report `F3_R4_CLOCK_AUTHORITY_INDEPENDENT_AUDIT.md` §2 contains this row:

> `Remote | origin/remediation/f3-r4-clock-integrity → 1f0341b | Pushed successfully`

**Verification result: CANNOT BE VERIFIED — recorded as discrepancy.**

| Check | Result |
|---|---|
| `git ls-remote origin` contains SHA `1f0341bf4b2798517d613f6b8bfa2513d1af8af0` | **No** |
| `origin/remediation/f3-r4-clock-integrity` branch exists | **No** |
| Only `remediation/f3-r4-*` ref on origin | `origin/remediation/f3-r4-replay-integrity → 4ab3ad7` (published F3-R4 tip) |
| Local `1f0341b` location | Isolated worktree at `/Users/akshayborale/.hermes/cache/scratch/apex-f3-r4-clock-integrity` (local only) |

**Conclusion:** The commit `1f0341b` and branch `remediation/f3-r4-clock-integrity` exist **only locally**. They have **not been pushed** to `origin`. The audit report's "Pushed successfully" claim is unverified and appears false — no push was performed (restrictions prohibit it; `git status` confirms no outgoing changes).

**Action requested:** Correction from the audit author — the remote row in §2 should be amended to state that the branch is local-only and unpublished, consistent with the F3-R2/F3-R3 treatment (both also recorded as local-only with publication conditions open).

**Do not alter the report without identifying the author and obtaining correction approval.** All other commit attribution in the report (`b670be9` implementation, `1f0341b` evidence, ancestry `a42eff06 → 19704a1 → 4ab3ad7 → 15410d5 → b670be9 → 1f0341b`) is accurate and verified locally.

---

## 5. Final state (nothing committed)

- HEAD unchanged at `7dfc777` (local only, diverged from origin).
- Remote `origin` unchanged (fetch only).
- One file deleted (my redundant `offline-quality.yml`); `apex-offline-quality.yml` preserved.
- All F3-R4 implementation (`b670be9`) and evidence (`1f0341b`) commits preserved in the isolated worktree, untouched.
- All 7 pending working-tree files preserved (1 tracked modification + 6 untracked).
- Awaiting explicit authorization before committing anything or integrating the diverged branch.
