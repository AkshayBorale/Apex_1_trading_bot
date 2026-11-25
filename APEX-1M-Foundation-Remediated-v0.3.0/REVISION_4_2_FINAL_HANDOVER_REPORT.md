> **HISTORICAL / SUPERSEDED:** Revision 4.2 handover. Its ETH fixture total `$1.05332/$1.06` is incorrect by 10× on price risk. Use `REVISION_4.3_FINAL_HANDOVER_REPORT.md` and `DOCUMENTATION_ARITHMETIC_AUDIT.md` for current results. The report is preserved as historical evidence and is not current acceptance evidence.

# APEX-1M Foundation — Revision 4.2 Final Handover Report

**Project version:** v0.4.0 Offline Release Candidate  
**Document:** APEX-PD-001 Revision 4.2  
**Working directory:** `/Users/akshayborale/Documents/APEX-1M-Foundation-Remediated-v0.3.0`  
**Package date:** 2026-11-25 (Asia/Calcutta)  
**Scope:** Documentation/design correction, project consistency audit and permitted offline verification.  
**G1:** **[BLOCKED]**. This report does not authorize implementation, Phase 2.3, broker diagnostics, deployment or trading.

## 1. Executive result

The five critical documentation/design findings were corrected in the active Revision 4.2 source. The v0.4.0 application, tests, migrations, risk engine, configuration and static audit were not modified. The current offline code checks pass: 247 tests passed, the static audit passed, and compileall passed after directing Python bytecode to permitted temporary storage (the exact requested command first failed because the host cache directory was not writable). The proposed statistical cost model, three-database writer topology and backup/recovery protocol are design only and remain unimplemented/unverified. G1 remains blocked.

This is not a claim that the project has no errors or that all Revision 4.2 acceptance criteria are met. Independent review and target-environment evidence remain necessary.

## 2. Files inspected

The initial audit records the project inventory, exact duplicate copies, current defects and planned changes in `REVISION_4_2_INITIAL_AUDIT.md`. Inspected in detail: `part1.md`, `part2.md`, `part3.md`; `ARCHITECTURE.md`; `DATABASE_SCHEMA.md`; `CAPITAL_PROTECTION.md`; blocker register and prior blocker descriptions; code/test/build inventory; manifest/checksum copies; existing rendered HTML/PDF inventory; review instructions and reports. Broad searches covered version labels, cost/statistical terms, writers, single-file and latency claims, backup/restore and blocker IDs across Markdown, Python and HTML files.

The directory has no usable Git repository metadata, so the code-preservation check used direct source/package SHA-256 equality and filesystem inspection rather than a Git diff.

## 3. File-by-file change summary

| File/group | Change |
|---|---|
| `REVISION_4_2_INITIAL_AUDIT.md` | Added pre-edit inventory, exact duplicate/outdated artifact findings, defects and correction plan. |
| `deliverables/stage-a/src/part1.md` | Revision 4.2 metadata, current five-finding summary, status-label definitions and corrected process topology; historical revisions labelled. |
| `deliverables/stage-a/src/part2.md` | Replaced cost model/examples/statistical policy; fixed database roles, latency, research writes, stale test references and cost-reserve naming. |
| `deliverables/stage-a/src/part3.md` | Corrected writer table, latency and backup/recovery design, threat controls, blocker references, future gates and unresolved-risk summary. |
| `ARCHITECTURE.md` | Added Revision 4.2 status and explicit distinction between v0.4.0 code and unimplemented architecture. |
| `DATABASE_SCHEMA.md` | Added Revision 4.2 status clarifying it documents current single-database code; no migration implementation is present in the file inventory. |
| `CAPITAL_PROTECTION.md` | Added Revision 4.2 status; runtime invariants preserved and cost model clearly identified as design only. |
| `PHASE_2_3_BLOCKERS.md` | Replaced conflicting lists with one authoritative, 16-entry register and legacy-ID traceability note. Package copy is synchronized. |
| `DELIVERABLE_A_HANDOVER_ASSESSMENT.md`, `DELIVERABLE_D_INDEPENDENT_REVIEW_PACKAGE.md`, `REMEDIATION_REPORT_V040.md` | Preserved original reports and added explicit historical/superseded status notes. |
| `AUDIT_REPORT.md`, `CODEX_INITIAL_AUDIT.md`, `CODEX_REMEDIATION_REPORT.md`, `CLAUDE_HANDOVER_CHECKPOINT.md`, `SECURITY_SCAN_REPORT.md` | Marked as historical artifacts, not current Revision 4.2 evidence. |
| `TEST_REPORT.md`, `TEST_OUTPUT.txt` | Replaced stale run summary with this exact offline verification and complete verbose output. Prior report retained under package history. |
| `tools/documentation_audit.py` | Added documentation-only consistency/hash checker; existing `tools/static_audit.py` unchanged. |
| `FUTURE_ARCHITECTURE_TEST_MATRIX.md` | Added detailed cost, statistical, writer, backup and documentation specifications; all marked `[REQUIRED — NOT EXECUTED]`. |
| `FIVE_FINDING_TRACEABILITY.md`, `REVIEW_DECISIONS_REQUIRED.md` | Added finding-to-evidence mapping and outstanding independent/owner decisions. |
| `GPT_INDEPENDENT_REVIEW_PACKAGE/E_reviewer_instructions/REVIEWER_INSTRUCTIONS.md` | Replaced with Revision 4.2 review questions, status definitions and G1 boundary. |
| `CHANGELOG.md`, `RELEASE_NOTES.md` | Added Revision 4.2 documentation-only entries. |
| `deliverables/stage-a/build.py` | Changed output name to `APEX-PD-001-StageA-rev4.2.html`; package copy can build from synchronized `B_source_documents/`. |
| `deliverables/stage-a/APEX-PD-001-StageA-rev4.2.html` | Rebuilt from current Revision 4.2 Markdown. |
| `GPT_REVIEW_MANIFEST.md`, `SHA256SUMS.txt`, review-package files | Regenerated after the final source, report, evidence and package inventory are frozen. |

**Protected and unchanged:** all `app/` modules; all existing test implementations; migration implementation; config and risk engine; `tools/static_audit.py`; the existing v0.4.0 ZIP. No implementation was performed. The package copies of code and tests are byte-identical to the project copies.

## 4. Five-finding technical resolution matrix

| Finding | Original issue and root cause | Correction and rationale | Verification / actual result | Limitations / final status |
|---|---|---|---|---|
| F-1 — Cost normalization | BTC commission was overstated 100×; BTC swap arithmetic was wrong; ETH conversion could multiply an already monetary value by ETH price; unit/volume/FX conventions were implicit; q99 × 2.58 was not a justified tolerance bound. | `part2.md` §6.10 defines units, exclusive tick-value or contract-value methods, executable-side pricing, one-time FX conversion and separate charge functions. Examples are hypothetical and recalculate XAU/BTC/ETH line by line. Statistical estimates use empirical observations with sample/uncertainty limits; unsupported evidence refuses. | Independent Decimal arithmetic reproduced the examples: BTC commission `$0.122480`; 8-bar BTC swap fixture `0.000024 BTC = $1.469760`; BTC total `$3.595240`, rounded upward `$3.60`; XAU `$6.1100`; ETH `$1.0533200`, rounded upward `$1.06`. Budget in each example `$50`; all fixture totals pass. Future COST-01…18 tests specified, not executed. | Broker specs are unknown; no XM specifications were invented. Model is design only. F-1: **[PARTIAL]** corrected in documentation, not independently reviewed or implemented. |
| F-2 — Cost breach policy | Prior 5%-of-50, immediate contractual and >2× statistical rules left 1×–2× undefined and let a rolling rate obscure an individual breach. | `part2.md` §6.10.5 contains one table: any statistical cost above 1× suspends new entries immediately; above 2× escalates severity and invalidates the model; contractual excess halts; missing/stale/inconsistent evidence refuses; reactivation requires incident closure, fresh evidence and human approval. No rolling exception. | Cross-document source review and documentation audit; STAT-01…06 future tests specify persistence, breach and reactivation cases. | Runtime behavior is not implemented or tested. F-2: **[PARTIAL]** design corrected, independent review pending. |
| F-3 — Database writer ownership | Writer tables/process diagrams conflicted; research looked writable; advisory lock/canary could not prevent another process opening a DB writable; same-identity mode weakened isolation. | `part1.md` §3.2, `part2.md` §5.1 and `part3.md` §5.1.1 define sole writers `apex-gate` / `core.db`, `apex-sealer` / `evidence.db`, `apex-learn` / `learning.db`; research and API are read-only; research submits jobs. OS identities/ACLs on DB, WAL/SHM and parent directories enforce ownership. Same-identity production mode is blocked. | Role tables and process diagrams reviewed; WRITER-01…10 future adversarial tests specify unauthorized opens, duplicate writers, PID reuse and crash cases. | Target OS permission feasibility is unproven (B-16); no architecture implementation exists. F-3: **[PARTIAL]** design corrected, deployment remains blocked. |
| F-4 — Single-file fallback and latency | Old fallback relied on hard 20 ms lock cap from a progress handler, although the handler counts VM steps and cannot bound I/O/fsync. | Active design has three mandatory files and no single-file profile. `part2.md` §5.5/§5.10 and `part3.md` §5.5 require target-host p50/p95/p99/max observations, sample/environment/load details and fail-closed configured deadlines; no fixed 20 ms wall-clock guarantee. Historical statements are labelled and excluded from current package. | Active-source audit scan plus rendered HTML source inspection. | No target-host latency run was possible or claimed. F-4: **[PARTIAL]** operative contradiction removed, measurements and thresholds remain open. |
| F-5 — Backup/recovery | Sequential generation markers could leave partial state; digest fields risked circular hashing; three renames were described as group atomic. | `part3.md` §5.8 specifies coordinated writer fence; staged SQLite backups; per-file SHA-256; canonical external UTF-8 manifest payload excluding its own digest/HMAC fields; separately authenticated HMAC envelope; verification before publication; restore to versioned staging; one active-generation pointer; previous generation retained. Filesystem atomic rename/flush assumptions are explicit and failure blocks startup/publication. | Architecture inspection and BACKUP-01…19 future crash/hash/HMAC/replay tests; documentation/package hash verification is separate from future backup tests. | No backup implementation, target filesystem proof or restore drill exists (B-11, B-15). F-5: **[PARTIAL]** design clarified, independent recovery review pending. |

The detailed trace is in `FIVE_FINDING_TRACEABILITY.md`.

## 5. Cost equations and illustrative calculations

Primary method when verified tick metadata is account-currency per tick per one volume unit:

`N_ticks = abs(P_entry - P_SL) / T`

`PriceRisk_A = N_ticks × TV × V`

Alternative only when the broker contract multiplier is verified:

`PriceRisk_Q = D_price × C × V`; `PriceRisk_A = PriceRisk_Q × FX_QA`

Methods are not combined. If both are present, independently compare and reject material discrepancies. Add costs once in account currency: `Commission_A + Swap_A + Fees_A + AdditionalSlippage_A + FXCost_A`, plus any distinct stress reserve. The observed spread is already in ask/bid executable prices; only non-overlapping widening may be separately reserved. Final planned risk must not exceed `current_equity_A × 0.005`, with upward rounding and minimum-lot refusal.

Recalculated fixture totals: XAUUSD `$6.11`; BTC `$3.60` (including the corrected 8-bar swap); ETH `$1.06`. They use hypothetical metadata, not broker specifications, and each has a `$50` budget on `$10,000` equity. These examples validate arithmetic, not expected execution costs or a loss guarantee.

## 6. Statistical breach policy

The statistical estimator is an empirical order statistic over defined adverse-cost episodes with provenance, quantile convention, sample count, observation window, regime/dependence assessment and uncertainty statement. An already estimated q99 is not multiplied by 2.58. Insufficient, dependent without adjustment, stale, expired or inconsistent evidence produces `RISK_ALLOWANCE_UNSUPPORTED`/refusal. Statistical allowance is not a guaranteed maximum. A breach above 1× triggers symbol suspension; above 2× escalates incident severity. Actual costs reconcile to the simulated outcome once. Pre-trade 0.5% sizing is not an absolute market loss ceiling under gaps or discontinuities.

## 7. Writer topology and backup protocol

**Writers:** gate→`core.db`; sealer→`evidence.db`; learn→`learning.db`. Research, API and dashboard are read-only. OS identities and permissions on each DB and its WAL/SHM/parent directory are the security boundary. If the target OS cannot enforce this, deployment remains blocked; advisory locks and authorizers are supplementary.

**Backup:** coordinated fence and shared epoch; three staged SQLite snapshots; integrity/schema/chain checks; finalized per-file hashes; canonical external manifest digest with digest/HMAC excluded from its own payload; HMAC-SHA-256 envelope with separately protected key; verified immutable generation; one atomically replaced active-generation pointer. Restore validates files, epochs, hashes, HMAC, schema, chains and projection in staging before pointer switch. There is no claim that three file renames form an atomic group. Filesystem durability assumptions must be demonstrated before use.

## 8. Blocker register

`PHASE_2_3_BLOCKERS.md` is the only current register, with B-1…B-16. It provides root cause, category/status, dependencies, evidence, objective acceptance criteria, owner, gate and source reference. It consolidates duplicated G1/review issues and security tooling entries, records that historical documents reused some blocker numbers for different findings, and keeps target writer enforcement distinct (B-16). Every blocker is open; no count change is treated as resolution.

## 9. Status-label policy

`[IMPLEMENTED]` means code exists; `[TESTED]` means executed test with retained result; `[VERIFIED]` means reproducible/independent evidence; `[DESIGN]` means proposed only; `[ASSUMPTION]` requires evidence; `[REQUIRED — NOT EXECUTED]` is specified but not run; `[UNVERIFIED]` is unproven; `[PARTIAL]` means some criteria met; `[BLOCKED]` means a dependency/authorization prevents progress. The reviewer instructions apply these definitions and prohibit design-only pass claims.

## 10. Documentation consistency audit

`tools/documentation_audit.py` is documentation-only and does not alter `tools/static_audit.py`. It checks Revision 4.2 metadata, blocker IDs/references, three-database naming and writer roles, absence of operative single-file fallback and hard 20 ms wall-clock guarantee, breach policy, backup publication, future-test labels, reviewer references, package inventory and package-relative hashes. Complete output is in `D_verification/documentation_audit.txt`: **PASS, 16/16 checks**, including verification of every package-relative checksum entry.

## 11. Existing code verification

- Compile operation: exact command initially exited 1 because Python attempted to write under an inaccessible host cache directory; rerun with `PYTHONPYCACHEPREFIX=/private/tmp/apex-rev42-pycache` exited 0.
- `python3 tools/static_audit.py`: exit 0; 6 app modules parsed, offline boundary and migration call graph clean.
- `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -v --ignore=GPT_INDEPENDENT_REVIEW_PACKAGE`: exit 0; **247 passed, 0 failed, 0 skipped**, 1.62 s on Python 3.9.6, pytest 8.4.2, macOS 27.0.1/Darwin 27.0.0 arm64, SQLite 3.54.0.
- Full verbose pytest output is included as `TEST_OUTPUT.txt` and package copy.
- The Python/pytest versions match the prior report. The prior report did not record kernel or SQLite versions; full environment equivalence is not established.
- No application code or tests changed. No dependencies installed.

Linux RSS and external SAST/lint/type checks were not run. No Linux RSS or external security completion is claimed.

## 12. Future architecture tests not executed

`FUTURE_ARCHITECTURE_TEST_MATRIX.md` contains 64 detailed cost, statistical, writer, backup and documentation tests. Every row is `[REQUIRED — NOT EXECUTED]`. The existing 247 tests cover v0.4.0 code only and do not verify the proposed three-database architecture.

## 13. HTML/PDF status

`APEX-PD-001-StageA-rev4.2.html` was rebuilt from the Revision 4.2 Markdown (173,498 bytes in the final package). Structural inspection found the Revision 4.2 title, 49 HTML tables with semantic/repeating table headers, 9 preformatted diagrams/code blocks, print `@page` A4 width/margins, and no missing source sections in the generated output. The longest preformatted line is 107 characters; the print CSS must preserve that width without clipping. Equations render as text/code expressions rather than MathML; they remain readable. The document has a title/header but no running page footer. No PDF was generated, so printed page breaks and repeated headers were not visually inspected; no supported `wkhtmltopdf`, `weasyprint`, or Chromium renderer was found on this host. Existing rev2/rev3/rev4.1 outputs are historical and excluded from the acceptance package.

## 14. Current review package inventory

The acceptance package contains the requested `A_review_summary`, `B_source_documents`, `C_code_test_evidence`, `D_verification`, `E_reviewer_instructions`, `GPT_REVIEW_MANIFEST.md`, and package-relative `SHA256SUMS.txt`. Prior package-only deliverable reports and rev3/rev4.1 HTML are retained under `H_historical/README.md` and excluded from current acceptance. Package inventory and per-file sizes/hashes are listed in `GPT_REVIEW_MANIFEST.md`.

The v0.4.0 ZIP already present in `dist/` is the owner's existing artifact. It was not created or replaced by this work.

## 15. Checksum verification

Package SHA-256 entries use package-relative paths and omit `SHA256SUMS.txt` from its own entries. Every listed file is verified by the documentation audit. The package checksum-manifest SHA-256 is `f7575adb49fd52ffb4fa1bfa8ee4a55bb2350d03afeafe59ca9258e2ba7241df`. This digest is reported only in the project-root copy of this final report, which is outside the package checksum set; this avoids a self-referential checksum. The synchronized package copy of this report contains its package-relative hash in `SHA256SUMS.txt`, but does not embed the checksum-manifest digest.

## 16. Remaining unresolved risks

| Acceptance criterion | Result | Evidence / remaining work |
|---|---|---|
| Cost math dimensionally valid; all three fixture examples independently recalculated | **Met for documented fixtures** | Decimal arithmetic reproduced. Broker-specific sizing semantics remain unverified. |
| Statistical uncertainty disclosed; no invalid q99 × 2.58 guarantee | **Met in design text** | Empirical estimator, sample limits, tail/regime caveats and fail-closed behavior documented; independent statistical review pending. |
| One writer per DB; research read-only; actual OS permissions enforce ownership | **Partially met** | Role topology and enforcement boundary specified; target-host ACL proof and WRITER test execution remain blocked (B-16). |
| No active single-file fallback or hard 20 ms wall-clock guarantee | **Met in active design** | Documentation audit passed; historical references are explicitly marked and excluded from the current package. |
| Backup hashes non-circular; one-generation publication and restore pointer defined | **Partially met** | Canonical external manifest and pointer protocol specified; filesystem durability proof, implementation and restore drill remain open (B-11, B-15). |
| Blocker register unique and meaningful | **Met as documentation** | One 16-entry authoritative register; all active source references resolve. Blockers themselves remain open. |
| Documentation audit passes | **Met** | 16/16 checks pass; complete output in the package. |
| Existing v0.4.0 tests pass unchanged | **Met on this macOS host** | 247 passed; Linux RSS and target-host performance remain unverified. |
| Every package checksum verifies | **Met** | 36 package-relative entries pass; manifest digest stated in §15. |
| HTML reflects current source and no unsupported implementation/broker claims remain | **Partially met** | Rebuilt and structurally inspected. No PDF renderer was available; HTML has no running page footer and PDF page-break behavior was not inspected. |
| All future architecture tests pass | **Unmet / not executed** | 64 required architecture tests are specifications only; no implementation is authorized. |

- No independent technical review has accepted the cost equations, estimator, writer topology or backup/recovery design.
- No actual broker metadata or cost evidence exists; no XM specifications are claimed.
- Actual losses can exceed planned risk under gaps and execution discontinuities.
- Target OS permissions may not support one enforceable writer per database.
- Target filesystem rename/flush durability and backup/restore behavior are unverified.
- No target-host latency characterization, Linux RSS, external SAST, or recovery drill exists.
- The proposed architecture has no implementation or passing architecture tests.
- Historical blocker IDs were reused inconsistently in prior reports; current blocker IDs are authoritative only in the consolidated register.

## 17. G1 status and authorization

G1 remains **[BLOCKED]**. Only the project owner can authorize a gate transition. This assignment completed documentation corrections, package preparation and offline verification only. It does not authorize implementation, Phase 2.3, XM/MT5 access, VPS/SSH/Wine changes, demo/live trading, deployment, installation, or changes to the baseline EA.

**Next action:** independent review of the actual Revision 4.2 source package and its evidence. Any unmet acceptance criterion remains unresolved until that review and the required target-environment evidence exist.
