# APEX-1M — Clean R8 Integration Preparation (Proposal)

**Repository:** `/Users/akshayborale/Documents/GitHub/Apex_1_trading_bot`
**Mode:** Read-only investigation + proposal. No commits, merges, rebases, cherry-picks, resets, deletions, or pushes performed.

---

## 1. Complete Git status and file enumeration

### Current branch: `fix/int001-r8-rejection-provenance` (HEAD `7dfc777fee771ea99ff1d203e2e7973481fb5dc7`)

#### Modified tracked file (1)
| File | Change type | Summary |
|---|---|---|
| `APEX-1M-Foundation-Remediated-v0.3.0/tests/pipeline/test_pipeline_portfolio.py` | modified (uncommitted, working tree) | Rewrote `test_daily_trade_cap_is_shared_across_symbols` from single-symbol `_single_sim_run` to multi-symbol `PipelineOrchestrator.run_portfolio` with sequential 20-minute `quick_win` evaluation times across 6 real symbol names (XAUUSD, BTCUSD, ETHUSD, XAUUSD_2, BTCUSD_2, ETHUSD_2). Asserts `total_trades == 5` and a `DAILY_TRADE_LIMIT` rejection. |

#### Untracked files (7)
| File | Type | Purpose |
|---|---|---|
| `BRANCH_DIVERGENCE_INVESTIGATION.md` | untracked | Branch-divergence investigation report (this series) |
| `F3_R1_EXTERNAL_INDEPENDENT_SECURITY_AUDIT.md` | untracked | External audit report (F3-R1) |
| `F3_R2_EXTERNAL_INDEPENDENT_SECURITY_AUDIT.md` | untracked | External audit report (F3-R2) |
| `F3_R3_EXTERNAL_INDEPENDENT_SECURITY_AUDIT.md` | untracked | External audit report (F3-R3) |
| `F3_R4_CLOCK_AUTHORITY_INDEPENDENT_AUDIT.md` | untracked | External audit report (F3-R4 clock authority) |
| `FINAL_PRE_PUBLICATION_RECONCILIATION.md` | untracked | Pre-publication reconciliation report |
| `G1_READINESS_ASSESSMENT.md` | untracked | G1 readiness assessment |

### Discrepancy resolution: six vs seven enumerated files

Earlier reporting described "six untracked + one modified = seven pending." The accurate enumeration is **seven untracked + one modified tracked = eight total pending changes**. The untracked count is seven (not six): `BRANCH_DIVERGENCE_INVESTIGATION.md` was the seventh file, previously omitted from some counts. There is no inconsistency once `BRANCH_DIVERGENCE_INVESTIGATION.md` is counted: **7 untracked + 1 modified tracked = 8 pending changes**.

---

## 2. Baseline verification

| Item | Verified value |
|---|---|
| Remote branch | `origin/fix/int001-r8-rejection-provenance` |
| Remote tip full SHA | `cb4d87eaa6d068ee6aa7f85ccc05dfccb68291dc` (verified via `git rev-parse`) |
| Local HEAD | `7dfc777fee771ea99ff1d203e2e7973481fb5dc7` |
| `git fetch origin` | succeeded (read-only, no push) |
| Remote tip commit subject | `fix(int001): validate RiskApproval before registering in portfolio_approvals` |
| Remote tip files changed | `orchestrator.py` (+9/−1), `test_portfolio_sequential_approval_issuance.py` (+70) |

---

## 3. Remote implementation of `test_pipeline_portfolio.py` (at `cb4d87e`)

Inspected via `git show cb4d87e:.../test_pipeline_portfolio.py` and validated by running it in an isolated integration worktree (4 passed).

### Remote `test_daily_trade_cap_is_shared_across_symbols`
- **Symbols:** 6 synthetic symbols `SYM_0` … `SYM_5`
- **Spacing:** 80 minutes apart (`timedelta(minutes=80 * index)`)
- **Helpers:** `make_multi_symbol_trend_engine`, `make_multi_symbol_pipeline_config`, `make_strategy_engine_with_symbols`
- **Driver:** `PipelineOrchestrator.run_portfolio(symbol_times)`
- **Assertions:** `len(trades) == 5`, exactly one `DAILY_TRADE_LIMIT` rejection, no `POSITION_ALREADY_OPEN`
- **Sibling tests in same class:** `test_two_simultaneous_signals_open_only_one_position`, `test_symbol_ordering_does_not_change_risk_outcomes`
- **Additional class:** `TestRunPortfolio::test_run_portfolio_executes_with_shared_run_id`
- **Result in isolation worktree:** **4 passed** (entire file)

The remote version already fully implements the multi-symbol daily-trade-cap test that the local working tree attempts to rewrite.

---

## 4. Comparison: local rewrite vs remote daily-trade-cap test

| Aspect | Local working-tree rewrite | Remote `cb4d87e` version |
|---|---|---|
| Symbols | 6 real names: XAUUSD, BTCUSD, ETHUSD, XAUUSD_2, BTCUSD_2, ETHUSD_2 | 6 synthetic: `SYM_0` … `SYM_5` |
| Spacing | 20 minutes | 80 minutes |
| Helpers | `make_multi_symbol_trend_engine`, `make_multi_symbol_pipeline_config`, `make_strategy_engine_with_symbols` | Same three helpers |
| Driver | `PipelineOrchestrator.run_portfolio(symbol_times)` | Same |
| Trade-cap assertion | `total_trades == 5` + `DAILY_TRADE_LIMIT` in any rejection | `len(trades) == 5` + `DAILY_TRADE_LIMIT` count == 1 + no `POSITION_ALREADY_OPEN` (stricter) |
| Context | Single test only | Full class + `TestRunPortfolio` sibling |
| Status in baseline | Uncommitted local working-tree change | Already present and passing at `cb4d87e` |

### Does the local version add meaningful coverage?

**Partially.** Both test the same core property (shared daily-trade cap across multiple symbols via `run_portfolio`). The local variant's distinguishing features:
- Real symbol names (XAUUSD, BTCUSD, ETHUSD) — more semantically meaningful for a trading bot than `SYM_0`…`SYM_5`.
- 20-minute spacing vs remote's 80 minutes — tighter packing, but both keep positions closed before the next signal.

However, the remote version is **stricter** (explicitly asserts no `POSITION_ALREADY_OPEN`) and lives alongside `TestRunPortfolio` shared-run-id coverage. Since remote `cb4d87e` **already contains** an equivalent multi-symbol daily-trade-cap test, the local rewrite is **redundant as a coverage addition** — it does not test anything the remote baseline does not already cover. Its only delta is symbol-name realism, which is cosmetic for the cap rule being tested.

---

## 5. Redundancy confirmation: local commit `7dfc777` vs remote `cb4d87e`

`git log` confirms `cb4d87e` has the same subject: `fix(int001): validate RiskApproval before registering in portfolio_approvals`.

| Local `7dfc777` element | Present in remote `cb4d87e`? | Evidence |
|---|---|---|
| `orchestrator.py`: `if isinstance(approval, RiskApproval):` guard before `portfolio_approvals[signal.signal_id] = approval` | **Yes** | `git show cb4d87e:...orchestrator.py` contains the guard |
| Invalid factory returns still passed to simulator, never registered | **Yes** | Remote commit message states this explicitly |
| `test_portfolio_sequential_approval_issuance.py::test_invalid_factory_return_none_is_rejected_without_trade` | **Yes** | Confirmed present in remote test file |
| `orchestrator.py` (+9/−1), test file (+70) | **Yes** | Remote `cb4d87e` stat: `orchestrator.py | 9 ++-`, test file `| 70 ++++++++++++++++++++++` |

**Conclusion:** Local commit `7dfc777` is **fully redundant** — remote `cb4d87e` already contains every change it makes. Integrating `7dfc777` onto `cb4d87e` would add no new coverage and risks a conflict on `orchestrator.py` (both touch the approval-registration block).

---

## 6. Isolated integration branch

Created (without disturbing the existing main worktree):

| Attribute | Value |
|---|---|
| Worktree | `/Users/akshayborale/.hermes/cache/scratch/apex-r8-integration` |
| Branch | `integration/r8-clean-baseline` |
| Base commit | `cb4d87eaa6d068ee6aa7f85ccc05dfccb68291dc` (verified remote tip) |
| Existing main worktree | Untouched (still at `7dfc777` with uncommitted `test_pipeline_portfolio.py` change) |

Validated in the integration worktree:
- `tests/pipeline/test_pipeline_portfolio.py`: **4 passed**
- `tests/pipeline/test_portfolio_sequential_approval_issuance.py`: **11 passed**

The remote baseline is clean and green. No changes were transferred into it.

---

## 7. File-by-file integration proposal

**Strategy:** Create the integration branch from remote `cb4d87e` (already contains everything of value from local `7dfc777` and a complete multi-symbol daily-trade-cap test). Transfer **nothing** from local `7dfc777` (redundant). For the uncommitted working-tree `test_pipeline_portfolio.py` rewrite, do **not** transfer it as-is — remote already has an equivalent, stricter test. If real symbol names are desired, they can be added as a separate, deliberate enhancement on top of `cb4d87e`, not as a blind port.

| File | Local change | Remote `cb4d87e` already has it? | Integration action |
|---|---|---|---|
| `app/pipeline/orchestrator.py` | `isinstance(approval, RiskApproval)` guard (commit `7dfc777`) | **Yes — identical guard present** | **Skip.** Redundant. |
| `tests/pipeline/test_portfolio_sequential_approval_issuance.py` | `test_invalid_factory_return_none...` (commit `7dfc777`) | **Yes — identical test present** | **Skip.** Redundant. |
| `tests/pipeline/test_pipeline_portfolio.py` | Multi-symbol `run_portfolio` daily-trade-cap rewrite (uncommitted working tree) | **Yes — equivalent test present** (stricter: asserts no `POSITION_ALREADY_OPEN`) | **Skip as-is.** Remote version is complete. Optional: re-add real-symbol-name variant only as a separate deliberate enhancement, not a blind port. |
| `F3_R*_EXTERNAL_INDEPENDENT_SECURITY_AUDIT.md`, `G1_READINESS_ASSESSMENT.md`, `BRANCH_DIVERGENCE_INVESTIGATION.md`, `FINAL_PRE_PUBLICATION_RECONCILIATION.md` | Untracked reports (not source) | N/A — reports live outside source tree | **Do not transfer.** These are analysis artifacts, not source. Keep them in the existing worktree. |

**Net integration result:** Zero source files need transferring from local `7dfc777` or the working-tree rewrite onto `cb4d87e`. The integration branch at `cb4d87e` is already complete and green.

---

## 8. Validation plan (for any eventual integration)

Once authorized to proceed:

**Targeted tests (run in integration worktree at `cb4d87e`):**
- `tests/pipeline/test_pipeline_portfolio.py` — 4 passed (validated)
- `tests/pipeline/test_portfolio_sequential_approval_issuance.py` — 11 passed (validated)
- `tests/pipeline/test_pipeline_orchestrator.py` — orchestrator-level coverage
- `tests/pipeline/test_pipeline_portfolio_verification.py` — verification cross-check

**Full regression (run in integration worktree):**
- `python -m pytest -q tests` — full suite (baseline must remain green)
- `python -m compileall -q app tests tools` — compilation
- `python tools/static_audit.py` — static audit (offline boundary clean)
- `python tools/f3_r4_mutation_gate.py` — if applicable to this branch (mutation gate)
- Protected-file hash verification (the `PROTECTED_HASHES` tables in `test_safety_boundaries.py` / `test_simulation_offline.py`)

**Success criteria:** targeted tests pass, full suite green, static audit and compilation pass, no new failures introduced, SHADOW_SIM-only preserved (static audit confirms no broker/MT5/execution imports).

---

## 9. Reports requiring author correction

### F3-R4 remote-push claim (confirmed discrepancy)

`F3_R4_CLOCK_AUTHORITY_INDEPENDENT_AUDIT.md` §2 states:

> `Remote | origin/remediation/f3-r4-clock-integrity → 1f0341b | Pushed successfully`

**Verified false:**
| Check | Result |
|---|---|
| `git ls-remote origin` contains `1f0341bf4b2798517d613f6b8bfa2513d1af8af0` | **No** |
| `origin/remediation/f3-r4-clock-integrity` branch exists | **No** |
| Only `remediation/f3-r4-*` ref on origin | `origin/remediation/f3-r4-replay-integrity → 4ab3ad7` (published F3-R4 tip) |
| Local `1f0341b` location | Isolated worktree `.hermes/cache/scratch/apex-f3-r4-clock-integrity` (local only) |

**Action:** The audit report's remote-push claim is unverified and appears false — no push was performed (restrictions prohibit it). **Do not alter the report without identifying the author and obtaining correction approval.** Correction should amend §2 to state the branch/commit is local-only and unpublished, consistent with F3-R2/F3-R3 treatment.

All other F3-R4 report attribution (`b670be9` implementation, `1f0341b` evidence, ancestry `a42eff06 → 19704a1 → 4ab3ad7 → 15410d5 → b670be9 → 1f0341b`) is accurate and verified locally.

---

## Summary recommendation

1. **Base the clean integration branch on remote `cb4d87e`** (`integration/r8-clean-baseline` already created in scratch worktree, untouched).
2. **Do not transfer local `7dfc777`** — fully redundant (remote already has the RiskApproval guard + test).
3. **Do not transfer the uncommitted `test_pipeline_portfolio.py` rewrite** — remote already has an equivalent, stricter multi-symbol daily-trade-cap test. If real symbol names are wanted, add as a separate enhancement, not a port.
4. **Do not commit or push anything** — restrictions prohibit it. This proposal is read-only.
5. **Report the F3-R4 remote-push discrepancy to the audit author for correction** — do not rewrite the report unilaterally.
