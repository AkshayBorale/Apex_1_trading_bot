# APEX-1M — First Product Implementation Readiness and Design Package (Revision 4.2)

**Document:** APEX-PD-001, Revision 4.2 — corrected cost units, statistical breach policy, OS-enforced writer roles and crash-safe generation publication
**Stage:** A — design and readiness only. No implementation performed, no stage started, no gate open.
**Date:** 2026-11-25
**Supersedes:** Revision 4 (cost normalization, writer ownership, recoverable projections), Revision 3 (final technical clarifications), Revision 2 (independent-review corrections) and Revision 1 (Doc revision 6)
**Answers:** §20 items 1-12 of the First Product Implementation Master Specification
**Companion:** APEX-TA-001 Trust Architecture Proposal, revision 19 — a *proposal*, not an approved baseline

> [!IMPORTANT]
> G1 remains **BLOCKED — PENDING APPROVAL**. Revision 19 of APEX-TA-001 is still a proposal: no owner signature, no date, no independent acceptance of findings 1-2 or of conditions C-1...C-9. Nothing in this revision asserts or implies approval, and revision 3 does not request a new review until the owner decides D-1 and D-2. Implementation stays stopped at the architecture gate, as §2 of the specification requires.
>
> **Historical Revision 4.1 summary (superseded):** (1) cost normalization pipeline rewritten with two-stage calculation, K factor definition, worked examples, contractual vs statistical split, single breach decision table, and fail-closed behavior; (2) writer ownership in §5.1.1 made authoritative with process topology, OS-level exclusive lock protocol, ownership canary, dead-owner takeover, and rogue-writer detection; (3) single-file fallback withdrawn entirely from §5.1 and §5.5; (4) 20 ms lock-hold guarantee replaced with measured latency objectives calibrated in Stage D; (5) backup/recovery in §5.8 rewritten with fenced epoch protocol, generation markers, deterministic replay under pinned derivation version, and projection digest verification.
> **Revision 4.2 current corrections:** corrected dimensional cost model and illustrative examples; empirical uncertainty without q99 × 2.58; suspension on any statistical allowance breach; one OS-enforced writer per database with read-only research; no single-file profile or hard 20 ms wall-clock promise; canonical backup manifest and crash-safe single-pointer publication. Full specifications are in part2 §5.1/§5.5/§6.10 and part3 §5.1.1/§5.8.
>
> Historical Revision 4 and earlier corrections remain as context: three-file storage, cost refusal when evidence is absent, sparse-tick stop-first, audit-in-the-same-transaction durability, writer ownership via OS lock + canary, three-file mandatory (no single-file fallback). Revision 3's clarifications stand. Revision 2's claim that tuning SQLite timeouts could keep learning workloads from delaying risk decisions remains withdrawn.

This package is the design/readiness document for the v0.4.0 offline candidate. Revision 4.2 corrects five findings in the Revision 4.1 documentation and is offered for independent review. It does not authorize implementation. Status labels used across this package mean: `[IMPLEMENTED]` code exists; `[TESTED]` a test was executed and its result is retained; `[VERIFIED]` reproducible or independent evidence exists; `[DESIGN]` proposed architecture only; `[ASSUMPTION]` requires evidence; `[REQUIRED — NOT EXECUTED]` specified but not run; `[UNVERIFIED]` not proven; `[PARTIAL]` only some criteria met; `[BLOCKED]` stopped by a dependency or authorization. A design claim is never promoted to an implementation or verification claim by being restated.

---

## 0. Revision 4.2 change summary

| Finding | Revision 4.2 correction | Source |
|---|---|---|
| F-1 Cost mathematics | Unit-tagged tick-value/contract-value paths, executable-price inclusion rules, recalculated hypothetical XAU/BTC/ETH fixtures, empirical allowance uncertainty and fail-closed evidence requirements | `part2.md` §6.10.1–6.10.6 |
| F-2 Cost-breach policy | Above 1× statistical allowance suspends immediately; above 2× escalates; contractual breach halts; no rolling threshold exception | `part2.md` §6.10.5 |
| F-3 Database writers | One OS-permission-enforced writer per database; research is a read-only job submitter; same-identity fallback is blocked | `part1.md` §3.2; `part3.md` §5.1.1 |
| F-4 Fallback and latency | No single-file profile; no VM-step progress handler described as a wall-clock limit; target-host latency measurements and fail-closed deadlines specified | `part2.md` §5.1, §5.5, §5.10 |
| F-5 Recovery design | Canonical external manifest, independent file hashes/HMAC, coordinated snapshot, versioned staging and single active-generation pointer | `part3.md` §5.8 |

**[DESIGN]** What did **not** change, deliberately: the capital-protection invariants (0.5% per-trade cap, both 2.0% daily locks, one position, five trades per broker day, three-loss cooldown, 0.20 spread guard), `SHADOW_SIM`-only operation, APEX Magic 2002, the untouched baseline EA at Magic 1001, the read-only adapter boundary, and the rule that no strategy is deployed autonomously. No source file, test, schema or archive of v0.4.0 was modified to produce this revision.

### 0.1 Revision 4.1 baseline findings (historical; Revision 4.2 supersedes these designs)

| # | Finding against revision 3 | Resolution in revision 4 | Where |
|---:|---|---|---|
| 1 | Cost components may have different units; spread may be counted twice | One **normalization pipeline** to account currency, four stages, each applied exactly once; volume and conversion enter at named stages; the executable-price basis is mandatory, so spread is inside the price and only a **widening allowance** is added | §6.10.1-§6.10.3 |
| 2 | A high quantile is not a guaranteed maximum | Components split into **contractual** (broker-committed, evidenced) and **statistical** (a tolerance allowance with stated quantile, confidence, sample size and window). No quantile is called a maximum. Fail-closed states for an unsupportable allowance; immediate symbol suspension on a single realised breach, with the rolling rule kept as a second trigger | §6.10.4-§6.10.6 |
| 3 | An SQLite authorizer is connection-specific and cannot stop another process under the same OS identity | Process identities per role, OS-level file ownership and permissions, an **exclusive writer lock held for process lifetime**, a **writer-ownership canary**, startup refusal on a second writer, and the process diagram reconciled so each database has exactly one writer — research submits jobs instead of writing | §5.1.1, §3.2, §5.6 |
| 4 | A progress handler counts VM steps, not wall-clock, and cannot interrupt I/O or fsync | The **single-file fallback is removed**; three files are mandatory. The handler is described as a **work budget** and no wall-clock guarantee is claimed from it; wall-clock is bounded by one writer per file and by what is not run | §5.1, §5.5 |
| 5 | No consistent recovery point across three files; replay, retention and versioning unspecified | A **fenced backup epoch** with an epoch marker in every file, generation-mismatch refusal, deterministic replay from audit plus evidence under a pinned derivation version, and a **projection digest** verified by rebuilding twice | §5.8 |

**[DESIGN]** Two structural consequences. First, the risk path now depends on one fewer thing: it depends on *one writer per file*, not on a timeout or an authorizer, and every enforcement claim in §5.1.1 names the mechanism that provides it or says plainly that it does not. Second, "recoverable" is now a claim with an arithmetic test attached — a restored set is accepted only if three files share an epoch and the projection rebuilds to the recorded digest.

### 0.2 Revision 3 history (historical; not operative where superseded by Revision 4.2)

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

**[VERIFIED]** What the foundation does not provide is decisive: every input to the risk engine is a **caller-supplied snapshot** (`account_equity=`, `apex_positions=`, `commission_per_lot_rt=`, ...). The engine cannot authenticate any of it. That is the defect APEX-TA-001 addresses, and the reason the product cannot be built on the v0.4.0 calling convention. Review finding 2 is the same defect one layer up: even with sealed envelopes, a caller could hand the gate a *different* verified payload than the one the strategy reasoned over, unless verification and use are bound together (§4.4).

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
| **G1 — Architecture approval** | §2: "If the trust architecture is not approved, STOP implementation" | **BLOCKED — PENDING APPROVAL** | TA-001 revision 19 is a proposal. No owner signature, no date, no independent acceptance of findings 1-2, no recorded acceptance of conditions C-1...C-9 (§1.4) | Project owner, after independent review of revision 19 |
| **G2 — Broker access and evidence** | §5: real XM Demo bid/ask, candles, account and symbol metadata; §4: no mock data in the live demonstration | **BLOCKED** | No MT5 terminal, demo login or authorised read-only diagnostic is available to this host, and none is authorised. Symbol suffixes, contract and tick economics, commission and swap visibility are unverified | Project owner: provide terminal access and authorise a bounded read-only diagnostic |
| **G3 — Product-layer build** | §4-§14: adapter, intelligence engine, virtual execution, learning store, research engine, validation pipeline, 12-section dashboard, exports | **BLOCKED** | Zero of it exists, in this tree or elsewhere. This is new construction, not an increment on v0.4.0 | Engineering, after G1 and G2 are open |

**[DESIGN]** Two consequences follow and are respected throughout this document. First, G1 is a stop, so this package designs the product and does not start it. Second, G2 is why a live-data demonstration cannot be scheduled at all — which is not a reason to substitute synthetic data, prohibited by §4 and §19 of the specification.

**[DESIGN] Correction record.** Revision 1 stated G1 as "CLOSED" in the gate table and, three paragraphs later, that approval was outstanding. Both sentences cannot be true. The gate table above replaces the earlier one; the earlier wording is not carried forward anywhere in revision 2. The substance of revision 1's readiness argument is unchanged: the design layer is reviewable, the build layer is blocked.

### 1.2 What would change the verdict

| Gate | Opens when | Record required |
|---|---|---|
| G1 | Owner accepts revision 19 as the implementation baseline, with C-1...C-9 adopted as stage gates, and an independent reviewer records that findings 1 and 2 are closed | Dated approval entry naming the document, revision, conditions accepted, approver, and reviewer |
| G2 | A bounded, logged, order-free diagnostic session runs against XM Demo | Capability matrix produced by the probe of §6.2, signed into the evidence store |
| G3 | Stages B-F are built and each stage's gate in §12.5 passes | Per-stage acceptance record naming the tests that passed |

**[DESIGN]** None of these is satisfied by narrative. A claim of approval in a chat transcript is not an approval record; it becomes one only when written into the approval entry with a name and a date.

### 1.3 Approval status — the record as it stands

**[VERIFIED]** This is what was actually examined, and what it showed:

| Evidence examined | Result |
|---|---|
| TA-001 revision 19, verdict paragraph | "sufficiently precise for a separate implementation-planning review, subject to C-1...C-9" — a scope statement for review, not an approval |
| Owner signature, approval entry or dated sign-off in the document | none present |
| Independent reviewer acceptance of findings 1 and 2 | none recorded |
| Repository artefacts (release notes, changelog, audit reports) naming an architecture approval | none |
| Review commentary supplied in the project conversation | review **input** to revision 2; not an acceptance, not an approval, and not treated as either |

**[DESIGN]** Accordingly: no approval of revision 19 exists. ChatGPT has not approved it, the project owner has not approved it, and this document does not assert otherwise. The independent review that produced this revision reviewed *this package*; it did not accept the trust architecture, and its comments are not a substitute for the record G1 requires. Any future statement that G1 is open must cite the approval entry, not a conversation.

### 1.4 Foundation health

**[VERIFIED]** The v0.4.0 suite was run at the close of this assessment with `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q`: **247 passed**, exit status 0. This matters narrowly: the capital-protection guarantees the product depends on are green today, so a regression introduced by Stage B-F is detectable against a known-good baseline. It says nothing about broker behaviour, because the suite is synthetic by construction.

### 1.5 Assessment summary

| Dimension | Readiness | Note |
|---|---|---|
| Risk engine and limits | **Ready to reuse** | Implemented and tested; limits unchanged; must be re-fronted with verified evidence, not snapshots |
| Evidence / trust boundary | **Design ready, unapproved, code absent** | Precise enough to plan against; blocked by G1 |
| Broker adapter | **Blocked (G2)** | Every capability is an assumption until probed |
| Data model | **Design ready** | Schema 9 additive over 8; isolation rules now explicit (§5.5-§5.9) |
| Virtual execution | **Design ready** | Fill realism defined in §8; no exact-fill assumption remains |
| Research and validation | **Design ready** | Bias controls and holdout discipline defined in §9 |
| Dashboard and exports | **Design ready, stack undecided** | Requires D-3/D-4; no web stack installed on this host |
| Test strategy | **Design only** | Future requirements are in `FUTURE_ARCHITECTURE_TEST_MATRIX.md`; every architecture test remains `[REQUIRED — NOT EXECUTED]` |

**[DESIGN]** Readiness is asymmetric: the design layer is ready to be reviewed, the build layer is blocked, and a status report must not conflate them. Reading "design ready" as "start coding" would start work on an unapproved trust model against unavailable data.

---

## 2. Approved-architecture dependency status

### 2.1 Which revision, and what "approved" would have to mean

**[VERIFIED]** The latest trust-architecture document is revision 19, identifier APEX-TA-001; its heading and metadata carry the revision, while its panel title is stale and reads "v0.5.0-draft, Design Only".

**[DESIGN]** Approval requires, at minimum: (a) an independent reviewer recording that findings 1 and 2 are closed; (b) acceptance of conditions C-1...C-9 as binding stage gates; (c) an owner signature with a date. None exists (§1.3). Every dependency below is therefore **provisional**: this package plans against revision 19's text, not against an approved interface, and a change to any row invalidates the corresponding design section rather than being absorbed silently.

### 2.2 Dependency table

| Product requirement (§) | Architectural dependency | Approved? | Blocking effect |
|---|---|---|---|
| §6 read-only adapter | Evidence envelopes, sealer, key enrolment (TA-001 §3.5, §4.1) | No | The adapter's output format is undefined until the envelope schema is approved |
| §6 every signal through the risk gate | Point-of-use verification and the `evidence_id` API (TA-001 §3.4, §10.5) | No | Today's API takes snapshots; building on it encodes the defect |
| §7 virtual position engine | `VerifiedFacts`, bracket proof, three-valued `Money` (TA-001 §4.3, §10.4) | No | Cannot distinguish "zero commission" from "commission unknown" |
| §9 rotation of a submitted claim | Reconciliation ladder L0/L1/L2, `ATTRIBUTION_AMBIGUOUS` (TA-001 §3.2.1, §9) | No | Virtual positions have no safe restart semantics |
| §14 no restart clears a lock | Broker-date authority and lower-bound date model (TA-001 §5.3, §5.4) | No | Quiet-session rollover remains a deadlock by design |
| §13 audit exports | Chained digests, key lifecycle, restore epoch (TA-001 §3.5.1, §12.5) | No | The export manifest cannot state what the chain proves |

**[DESIGN]** Every row is the same finding: the product's correctness rests on the evidence boundary, and the evidence boundary is a proposal. Building on the v0.4.0 convention instead would be cheaper by roughly one stage and would produce a system whose risk decisions are only as trustworthy as its own caller — the failure the review rejected.

### 2.3 Consistency findings carried into this package

**[VERIFIED]** Revision 19 passes its own cross-reference checks after the §7.2 correction: the reconciliation flow branches on comment fidelity and netting, and no stale bundle or three-date references remain outside passages narrating revision 1 as history.

**[DESIGN]** Three architectural facts constrain the product design:
1. Absence of a tag is evidence only at the fidelity level the capture supports — so the adapter reports **comment fidelity per capture**, and every decision record carries that value.
2. Dates are a **lower bound**, not an agreement among derivations — so the learning store records the broker date and the evidence that established it, never a reconciled "true" date.
3. `RECONCILIATION_IMPOSSIBLE` and `ATTRIBUTION_AMBIGUOUS` are **terminal** — so the dashboard has a first-class manual-hold state, not a generic error banner.

### 2.4 What the review changed about how this package treats approval

**[DESIGN]** Three rules now apply to every section. No section may describe an unapproved interface as settled. Where a design choice depends on revision 19, the dependency is named inline (as in §4.4, §5.1, §6.2). And no stage may be declared complete on the strength of an approval that is not written down — the Stage A gate in §12.5 now requires the approval entry, not a statement that approval was discussed.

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
