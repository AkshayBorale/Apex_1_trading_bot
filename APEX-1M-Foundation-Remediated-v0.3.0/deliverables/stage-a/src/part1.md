# APEX-1M — First Product Implementation Readiness and Design Package (Revision 4.3)

**Document:** APEX-PD-001, Revision 4.3 — complete documentation audit and trust/cost corrections
**Stage:** A — design and readiness only. No implementation performed, no stage started, no gate open.
**Date:** 2026-11-25
**Application baseline:** v0.4.0 Offline Release Candidate. The directory name contains `v0.3.0` as historical packaging provenance, not the current application version.
**Supersedes:** Revision 4 (cost normalization, writer ownership, recoverable projections), Revision 3 (final technical clarifications), Revision 2 (independent-review corrections) and Revision 1 (Doc revision 6)
**Scope claim:** Earlier revisions claimed to answer §20 items 1-12 of a First Product Implementation Master Specification; that referenced specification is absent from the supplied tree, so coverage cannot be verified (B-22).
**Companion:** APEX-TA-001 revision 19 is referenced by earlier records but is absent from this project tree; its contents are unverified and it is not an approved baseline.

> [!IMPORTANT]
> G1 remains **BLOCKED — PENDING APPROVAL**. The referenced APEX-TA-001 revision 19 and master specification are absent from the supplied project tree; their contents and any claimed conditions cannot be verified. No approval is inferred. Implementation remains stopped; Phase 2.3 is not authorized.
>
> **Historical Revision 4.1 summary (superseded):** (1) cost normalization pipeline rewritten with two-stage calculation, K factor definition, worked examples, contractual vs statistical split, single breach decision table, and fail-closed behavior; (2) writer ownership in §5.1.1 made authoritative with process topology, OS-level exclusive lock protocol, ownership canary, dead-owner takeover, and rogue-writer detection; (3) single-file fallback withdrawn entirely from §5.1 and §5.5; (4) 20 ms lock-hold guarantee replaced with measured latency objectives calibrated in Stage D; (5) backup/recovery in §5.8 rewritten with fenced epoch protocol, generation markers, deterministic replay under pinned derivation version, and projection digest verification.
> **Revision 4.2 historical correction summary (superseded where identified by the Revision 4.3 master audit):** corrected dimensional cost model, breach policy, writer roles and backup design were documented; however, the ETH example still contained a 10× tick-value error and resulting understated total. Revision 4.3 corrects it and records additional trust-boundary and evidence gaps.
>
> Historical Revision 4 and earlier corrections remain as context: three-file storage, cost refusal when evidence is absent, sparse-tick stop-first, audit-in-the-same-transaction durability, writer ownership via OS lock + canary, three-file mandatory (no single-file fallback). Revision 3's clarifications stand. Revision 2's claim that tuning SQLite timeouts could keep learning workloads from delaying risk decisions remains withdrawn.

This package documents Revision 4.3 for the v0.4.0 offline candidate. It does not authorize implementation. The application baseline is v0.4.0 even though the containing directory has a `v0.3.0` name. Status labels mean: `[IMPLEMENTED]` code exists; `[TESTED]` a test was executed and result retained; `[VERIFIED]` reproducible/independent evidence exists; `[DESIGN]` proposed only; `[ASSUMPTION]` requires evidence; `[REQUIRED — NOT EXECUTED]` specified but not run; `[UNVERIFIED]` not proven; `[PARTIAL]` some criteria met; `[BLOCKED]` stopped by dependency/authorization. No narrative restatement promotes design to implementation or verification.

---

## 0. Revision 4.3 change summary

| Finding | Revision 4.2 correction | Source |
|---|---|---|
| F-1 Cost mathematics | Corrected ETH tick value from `0.001` to `0.01 EUR/tick/unit`; Decimal fixtures recalculate all assets and reconcile contract/tick methods | `part2.md` §6.10; `tools/documentation_arithmetic_audit.py` |
| F-2 Cost-breach policy | Above 1× statistical allowance suspends immediately; above 2× escalates; contractual breach halts; no rolling threshold exception | `part2.md` §6.10.5 |
| F-3 Database writers | One OS-permission-enforced writer per database; research is a read-only job submitter; same-identity fallback is blocked | `part1.md` §3.2; `part3.md` §5.1.1 |
| F-4 Fallback and latency | No single-file profile; no VM-step progress handler described as a wall-clock limit; target-host latency measurements and fail-closed deadlines specified | `part2.md` §5.1, §5.5, §5.10 |
| F-5 Recovery design | Canonical external manifest, independent file hashes/HMAC, coordinated snapshot, versioned staging and single active-generation pointer; no implementation or drill claimed | `part3.md` §5.8 |
| F-6 Evidence trust | Account, symbol, position/deal, sequence, timestamp, completeness and anti-replay binding added; local signature is not represented as proof of broker origin | `part2.md` §4.5; `MASTER_BLOCKER_REGISTER.md` |
| F-7 Broker-date and drawdown authority | Future dates, denominators, equity and APEX attribution require trusted capture lineage; caller values fail closed in the proposed design | `part2.md` §4.5; `part3.md` §5.1.2; `CAPITAL_PROTECTION.md` |
| F-8 Version and package integrity | Clarified directory v0.3.0 label vs v0.4.0 app; Revision 4.2 ETH claim superseded; missing trust proposal and referenced limitations artifact recorded | `MASTER_AUDIT_FINDINGS.md` |

**[DESIGN]** What did **not** change, deliberately: the capital-protection invariants (0.5% per-trade cap, both 2.0% daily locks, one position, five trades per broker day, three-loss cooldown, 0.20 spread guard), `SHADOW_SIM`-only operation, APEX Magic 2002, the untouched baseline EA at Magic 1001, the read-only adapter boundary, and the rule that no strategy is deployed autonomously. No source file, test, schema or archive of v0.4.0 was modified to produce this revision.

### 0.1 Revision 4.1 baseline findings (historical; Revision 4.2 superseded these designs; Revision 4.3 audit corrects additional defects)

| # | Finding against revision 3 | Resolution in revision 4 | Where |
|---:|---|---|---|
| 1 | Cost components may have different units; spread may be counted twice | One **normalization pipeline** to account currency, four stages, each applied exactly once; volume and conversion enter at named stages; the executable-price basis is mandatory, so spread is inside the price and only a **widening allowance** is added | §6.10.1-§6.10.3 |
| 2 | A high quantile is not a guaranteed maximum | Components split into **contractual** (broker-committed, evidenced) and **statistical** (a tolerance allowance with stated quantile, confidence, sample size and window). No quantile is called a maximum. Fail-closed states for an unsupportable allowance; immediate symbol suspension on a single realised breach, with the rolling rule kept as a second trigger | §6.10.4-§6.10.6 |
| 3 | An SQLite authorizer is connection-specific and cannot stop another process under the same OS identity | Process identities per role, OS-level file ownership and permissions, an **exclusive writer lock held for process lifetime**, a **writer-ownership canary**, startup refusal on a second writer, and the process diagram reconciled so each database has exactly one writer — research submits jobs instead of writing | §5.1.1, §3.2, §5.6 |
| 4 | A progress handler counts VM steps, not wall-clock, and cannot interrupt I/O or fsync | The **single-file fallback is removed**; three files are mandatory. The handler is described as a **work budget** and no wall-clock guarantee is claimed from it; wall-clock is bounded by one writer per file and by what is not run | §5.1, §5.5 |
| 5 | No consistent recovery point across three files; replay, retention and versioning unspecified | A **fenced backup epoch** with an epoch marker in every file, generation-mismatch refusal, deterministic replay from audit plus evidence under a pinned derivation version, and a **projection digest** verified by rebuilding twice | §5.8 |

**[DESIGN]** Two structural consequences. First, the risk path now depends on one fewer thing: it depends on *one writer per file*, not on a timeout or an authorizer, and every enforcement claim in §5.1.1 names the mechanism that provides it or says plainly that it does not. Second, "recoverable" is now a claim with an arithmetic test attached — a restored set is accepted only if three files share an epoch and the projection rebuilds to the recorded digest.

### 0.2 Revision 3 history (historical; not operative where superseded by Revision 4.2/4.3)

| # | Point raised against revision 2 | Resolution in revision 3 | Where |
|---:|---|---|---|
| 1 | WAL permits one writer; a 50 ms learning `busy_timeout` does not bound a transaction already running | Risk/audit, evidence and learning moved to **three separate database files**, so the gate's write lock is uncontended. Maximum lock-hold, gate latency budget, lock timeout and fail-closed behaviour specified. A single-file fallback is defined with its own hard limits and tests | §5.1, §5.5, §5.6, §5.10 |
| 2 | An arbitrary conservative commission estimate must not approve a trade | A defensible **maximum cost bound** defined per component, with evidence requirements, validity windows, use in sizing and in the 0.5% cap check, breach rule, and refusal (`COST_BOUND_UNVERIFIED`) when the bound cannot be established | §6.10, §8.5 |
| 3 | Sparse observations do not establish the price path | A path claim requires a verified contiguous tick sequence; otherwise **stop-first** plus `AMBIGUITY_STOP_FIRST` and `DATA_GAP`, recorded per exit, with a worst-case validation variant | §8.4, §9.5 |
| 4 | Latency and audit availability unspecified | Decision budget 250 ms p99 with a 1 000 ms hard ceiling, 250 ms lock wait, audit-failure blocking, crash recovery, startup invariant checks, and tests that prove no approval exists without a durable audit row | §5.10, §12.3, §12.4 |
| 5 | Wireframe sample values read as real data | Every wireframe value labelled illustrative, plus an explicit production first-run state that shows `NO VERIFIED DATA` until real XM Demo evidence is verified | §10.1, §10.1.1 |

### 0.3 Method and evidence base

**[VERIFIED]** The readiness assessment rests on inspection of the v0.4.0 candidate on this host, not on its release notes:

| Checked | Result |
|---|---|
| Application source | `app/` contains 6 modules: `risk_engine.py`, `db.py`, `models.py`, `config.py`, `symbol_validator.py`, `__init__.py` |
| Dependencies | `requirements.txt` declares only `pytest>=8.0.0`; no web framework, charting, PDF, MT5 binding or HTTP client exists |
| Broker integration | absent — `ARCHITECTURE.md` and `FUNCTION_CALL_MAP.md` both state there is no MT5/XM adapter, network client or order-send route |
| UI / dashboard | absent — no templates, static assets or web server in the tree |
| Learning / strategy engine | absent — no indicator, signal, strategy or learning module |
| Report export | absent — no CSV/JSON/PDF generator |
| Test suite | 4 test modules; result recorded in §1.5 |
| Schema | `PRAGMA user_version = 8`; 8 migrations, all transactional |
| Mode | `SHADOW_SIM` only; `REAL` structurally rejected; APEX Magic 2002; baseline Magic 1001 untouched |

**[VERIFIED]** What the foundation provides and the product must build on: the fail-closed risk gate with fixed limits, the single-slot reservation with monotonic states, the broker-date daily state with rollover archive, the signed deal-component reconciliation, and the chained HMAC audit log.

**[VERIFIED]** What the foundation does not provide is decisive: every input to the risk engine is a **caller-supplied snapshot** (`account_equity=`, `apex_positions=`, `commission_per_lot_rt=`, ...). The engine cannot authenticate any of it. A future evidence-bound design must prevent caller substitution and bind verification to use (§4.4-4.5). The previously cited APEX-TA-001 content is absent, so this audit does not rely on its claims.

### 0.4 Where each §20 artefact lives

| §20 item | Artefact | Section |
|---:|---|---|
| 1 | Implementation-readiness assessment | §1 |
| 2 | Approved-architecture dependency status | §2 |
| 3 | Component architecture | §3 |
| 4 | Data-flow diagram | §4 |
| 5 | Database and learning design | §5 |
| 6 | Read-only XM adapter design | §6 |
| 7 | Strategy lifecycle design | §7 |
| 8 | Virtual execution realism (added by review) | §8 |
| 9 | Research robustness and validation gates (added by review) | §9 |
| 10 | Dashboard wireframe | §10 |
| 11 | Report export specification | §11 |
| 12 | Security and test plan | §12 |
| — | Stage estimates, blockers, decisions | §13, §14, §15 |

---

## 1. Implementation-readiness assessment

### 1.1 Verdict and gate status

**Not ready to implement. No gate is open.**

Status vocabulary is fixed for this document, because revision 1's use of "CLOSED" was read two ways: **OPEN** = the gate's requirement is satisfied and evidenced; **BLOCKED** = not satisfied, and the block is technical or factual; **PENDING APPROVAL** = not satisfied, and only a named human decision can satisfy it.

| Gate | Requirement | State | Evidence for the state | Satisfied by |
|---|---|---|---|---|
| **G1 — Architecture approval** | Required trust architecture and owner decision | **BLOCKED — PENDING APPROVAL** | Referenced APEX-TA-001 revision 19 and the First Product Implementation Master Specification are absent from this project tree; no verifiable approval record is present in inspected artifacts | Project owner supplies/approves an exact baseline; independent reviewer evaluates it |
| **G2 — Broker access and evidence** | §5: real XM Demo bid/ask, candles, account and symbol metadata; §4: no mock data in the live demonstration | **BLOCKED** | No MT5 terminal, demo login or authorised read-only diagnostic is available to this host, and none is authorised. Symbol suffixes, contract and tick economics, commission and swap visibility are unverified | Project owner: provide terminal access and authorise a bounded read-only diagnostic |
| **G3 — Product-layer build** | Adapter, intelligence engine, virtual execution, learning store, research engine, validation pipeline, dashboard and exports | **BLOCKED** | These product-layer modules are absent from the inventoried tree; this is new construction, not an increment on v0.4.0 | Engineering, after required approvals and evidence gates |

**[DESIGN]** Two consequences follow and are respected throughout this document. First, G1 is a stop, so this package designs the product and does not start it. Second, G2 is why a live-data demonstration cannot be scheduled at all — which is not a reason to substitute synthetic data, prohibited by §4 and §19 of the specification.

**[DESIGN] Correction record.** Revision 1 stated G1 as "CLOSED" in the gate table and, three paragraphs later, that approval was outstanding. Both sentences cannot be true. The gate table above replaces the earlier one; the earlier wording is not carried forward anywhere in revision 2. The substance of revision 1's readiness argument is unchanged: the design layer is reviewable, the build layer is blocked.

### 1.2 What would change the verdict

| Gate | Opens when | Record required |
|---|---|---|
| G1 | Project owner approves an exact, supplied trust baseline and conditions; independent reviewer records findings and conditions | Dated approval entry naming document, revision/hash, scope, conditions, approver and reviewer |
| G2 | A bounded, logged, order-free diagnostic session runs against XM Demo | Capability matrix produced by the probe of §6.2, signed into the evidence store |
| G3 | Stages B-F are built and each stage's gate in §12.5 passes | Per-stage acceptance record naming the tests that passed |

**[DESIGN]** None of these is satisfied by narrative. A claim of approval in a chat transcript is not an approval record; it becomes one only when written into the approval entry with a name and a date.

### 1.3 Approval status — the record as it stands

**[VERIFIED]** The project tree was examined; this is what it contained:

| Evidence examined | Result |
|---|---|
| APEX-TA-001 revision 19 file | absent from the supplied project tree; prior descriptions cannot be independently checked |
| First Product Implementation Master Specification | absent from supplied project tree; §20/§4/§19 references are not independently resolvable here |
| Owner signature or dated approval artifact in inspected project files | none found |
| Repository artefacts (release notes, changelog, audit reports) naming an architecture approval | none |
| Review commentary supplied in the project conversation | review **input** to revision 2; not an acceptance, not an approval, and not treated as either |

**[DESIGN]** Accordingly, no approval can be verified from the supplied project tree. This report does not represent this audit as approval or acceptance of a missing trust architecture. G1 remains blocked until the exact baseline and a dated owner decision are present and independently reviewed.

### 1.4 Foundation health

**[VERIFIED]** The v0.4.0 suite was run at the close of this assessment with `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q`: **247 passed**, exit status 0. This matters narrowly: the capital-protection guarantees the product depends on are green today, so a regression introduced by Stage B-F is detectable against a known-good baseline. It says nothing about broker behaviour, because the suite is synthetic by construction.

### 1.5 Assessment summary

| Dimension | Readiness | Note |
|---|---|---|
| Risk engine and limits | **Ready to reuse** | Implemented and tested; limits unchanged; must be re-fronted with verified evidence, not snapshots |
| Evidence / trust boundary | **Incomplete, unapproved, code absent** | Trust root and referenced companion document unavailable; blocked by G1 |
| Broker adapter | **Blocked (G2)** | Every capability is an assumption until probed |
| Data model | **Design only** | Current one-file implementation is schema 8; three-file/schema 9 is a proposal and unimplemented |
| Virtual execution | **Design ready** | Fill realism defined in §8; no exact-fill assumption remains |
| Research and validation | **Design ready** | Bias controls and holdout discipline defined in §9 |
| Dashboard and exports | **Design ready, stack undecided** | Requires D-3/D-4; no web stack installed on this host |
| Test strategy | **Design only** | Future requirements are in `FUTURE_ARCHITECTURE_TEST_MATRIX.md`; every architecture test remains `[REQUIRED — NOT EXECUTED]` |

**[DESIGN]** Readiness is asymmetric: the design layer is ready to be reviewed, the build layer is blocked, and a status report must not conflate them. Reading "design ready" as "start coding" would start work on an unapproved trust model against unavailable data.

---

## 2. Approved-architecture dependency status

### 2.1 Trust-architecture source availability

**[VERIFIED — FILE INVENTORY ONLY]** Earlier Revision 4.2 prose names APEX-TA-001 revision 19 and cites its sections, but that artifact is not present in the project tree supplied for this audit. Its contents, revision, findings, conditions C-1…C-9, cross-references and claimed review outcome could not be inspected. Those earlier descriptions are not evidence in Revision 4.3. The missing dependency is B-22; no approval is recorded.

### 2.2 Dependency and approval rule

The evidence-bound gate, broker-date authority, account/drawdown provenance, writer topology and recovery protocol described here are proposals. Before implementation, the project owner must provide the exact trust architecture revision and hash or approve a replacement; an independent reviewer must assess it; the owner must make a dated decision naming scope and conditions. Until then, interfaces and stage gates remain provisional, G1 stays blocked, and no implementation starts.

### 2.3 Trust requirements that cannot be delegated to prose

Evidence origin and completeness require a defined trust root, broker/server/account identity binding, timestamps and sequence, freshness and replay controls, source completeness, point-of-use verification, and restart-safe high-water state. A local signature proves only local attestation/integrity unless its upstream source is independently authenticated. Reservation absence, current risk inputs and broker-day advancement remain unproven in v0.4.0. See part2 §4.5, part3 §5.1.2 and blockers B-5/B-6/B-17/B-18.

---

## 3. Component architecture

### 3.1 Principle

**[DESIGN]** The product is a ring of new subsystems around an unchanged core. The core — risk gate, reservation, daily state, accounting, audit — is reused as-is except for one surgical change: its inputs become verified-evidence handles instead of caller-supplied snapshots. Everything the specification adds sits outside that boundary and obtains data through it.

### 3.2 Process topology — one OS-enforced writer per database

**[DESIGN]** Proposed architecture only. `apex-gate` is sole writer of `core.db`; `apex-sealer` sole writer of `evidence.db`; `apex-learn` sole writer of `learning.db`. `apex-research` is read-only and submits jobs to `apex-learn`. API/dashboard are read-only. Separate OS identities and ACLs enforce writer ownership; a target that cannot enforce those permissions is blocked. The backup coordinator uses a controlled snapshot interface and publishes a verified generation through one active pointer (§5.8).

```text
apex-gate      [core.db RW]       [evidence.db RO] [learning.db RO]
apex-sealer    [core.db RO]       [evidence.db RW] [learning.db RO]
apex-learn     [core.db RO]       [evidence.db RO] [learning.db RW]
apex-research  [core.db RO]       [evidence.db RO] [learning.db RO]
               submits immutable jobs ----------------> apex-learn
API/dashboard  [core.db RO]       [evidence.db RO] [learning.db RO]
backup coordinator: coordinated fence + SQLite backup API; no general writer role
```

**[DESIGN]** These role permissions must be enforced by the operating system, not inferred from a process diagram. Research has no writable handle to `learning.db`; the backup coordinator cannot bypass the designated writers. Each service refuses startup when identity, ownership, file mode, lock state or required filesystem semantics are uncertain. This topology is not implemented in v0.4.0.

### 3.3 Module map

| Package | Purpose | Stage | Reuse? |
|---|---|---|---|
| `app/config.py`, `app/models.py` | Limits, typed proposals, deal components | existing | **reuse, unmodified** |
| `app/risk_engine.py` | Risk gate | existing | **reuse**; signature becomes `evaluate_risk_proposal(proposal, *, db_path, evidence_id)` |
| `app/db.py` | State, reservations, accounting, audit | existing | **reuse**; `core.db` schema 9 adds write-budget, epoch-marker and backup tables; evidence and learning move to their own files; a process-lifetime writer lock gates every open (§5.1.1) |
| `app/symbol_validator.py` | Symbol identity and economics | existing | **reuse**; fed from probed metadata, never constants |
| `app/evidence/` | Envelope types, sealer client, point-of-use verifier, handle type, key registry | new | — |
| `app/broker/` | Read-only adapter: capability probe, symbol discovery, capture windows, semantic probes | new | — |
| `app/market/` | Tick cache, M1/M5/M15 aggregation, session calendar, freshness | new | — |
| `app/indicators/` | EMA20/50, VWAP, ATR, volume, structure, regime classifier | new | — |
| `app/strategy/` | Strategy registry, rules, versioning, reproducibility harness | new | — |
| `app/sim/` | Virtual positions, fill model, gap handling, excursions, net P&L | new | — |
| `app/learn/` | Memory writers and query surfaces (A-E), bounded write queue | new | — |
| `app/research/` | Candidate generation, trial registry, backtest, OOS, walk-forward, holdout vault | new | — |
| `app/reports/` | CSV/JSON/PDF emitters, package builder, SHA-256 manifest | new | — |
| `app/api/` | Loopback read-only HTTP API for the dashboard | new | — |
| `web/` | Dashboard front end (stack: decision D-3) | new | — |

**[DESIGN]** Ten new packages, one modified interface, zero deleted modules. The baseline EA (Magic 1001) is not a package here: nothing in this tree links to `gold-agent`, and Stage B must not create such a link.

### 3.4 What is deliberately absent

**[DESIGN]** No `OrderSend`, `OrderModify`, `OrderClose`, pending-order call, `WebRequest` route, MQL5 include or socket to the trade server. Stage B's acceptance test is a static proof (§12.3), not a promise: a grep over the adapter package for the forbidden call names must return nothing, and the adapter's only write target is the local envelope file.
