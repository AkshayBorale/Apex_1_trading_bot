# APEX-1M — First Product Implementation Readiness and Design Package (Revision 4.3)

**Document:** APEX-PD-001, Revision 4.3 — complete documentation audit and trust/cost corrections
**Stage:** A — design and readiness only. No implementation performed, no stage started, no gate open.
**Date:** 2026-11-25
**Application baseline:** v0.4.0 Offline Release Candidate. The directory name contains `v0.3.0` as historical packaging provenance, not the current application version.
**Supersedes:** Revision 4 (cost normalization, writer ownership, recoverable projections), Revision 3 (final technical clarifications), Revision 2 (independent-review corrections) and Revision 1 (Doc revision 6)
**Scope claim:** Earlier revisions claimed to answer §20 items 1-12 of a First Product Implementation Master Specification; that referenced specification is absent from the supplied tree, so coverage cannot be verified (B-22).
**Companion:** APEX-TA-001 revision 19 is referenced by earlier records but absent from this project tree; its contents are unverified and it is not an approved baseline.

---

## 5. Database and learning-memory design (Revision 4.3)

### 5.1 Three mandatory database files

**[DESIGN]** Revision 4.3 requires three files. No single-file fallback is an active design option; this design is not implemented or target-host verified.

| File | Sole writer | Read-only processes | Contents |
|---|---|---|---|
| `core.db` | `apex-gate` | sealer, learn, research, API/dashboard | reservations, daily state, accounting, audit chain |
| `evidence.db` | `apex-sealer` | gate, learn, research, API/dashboard | evidence records, evidence chain, key registry |
| `learning.db` | `apex-learn` | gate, sealer, research, API/dashboard | projections, trials, strategy memory |

`apex-research` submits jobs and has no writable database role. OS identities and ACLs enforce ownership; if target permissions cannot isolate each database, deployment is blocked. See §5.1.1 for startup and recovery controls.

```
 core.db (schema 9)        evidence.db (v1)      learning.db (v1)
 ------------------        ------------------    ------------------
 reservations              evidence_records      observations, candles
 position_slot             evidence_chain        signals, outcomes
 daily_state, locks        evidence_keys         virtual positions/exits
 accounting                (sealer-written)      mistakes, strategies
 audit_chain                                     backtests, validations
 write_budget_log                                trial_registry, holdout
 backup_runs                                     data_quality, health
```

**[DESIGN]** Four invariants make the design structural rather than hopeful:
1. **The gate's write lock is uncontested.** `core.db` has exactly one writer process, and inside it the decision loop serialises writes.
2. **Evidence is durable before it is read.** The sealer commits, then publishes the id; a decision can only name an id already on disk, so the gate never waits on evidence.
3. **Audit commits with the decision.** Reservation and audit row are one transaction in `core.db` (§5.10), so no window exists in which an approval lacks its record.
4. **Learning is a projection.** `learning.db` is rebuildable from `core.db`'s audit log plus `evidence.db`; losing it costs latency, not truth.

**[DESIGN] Why no single-file profile?** A file-level layout does not provide the role isolation required here. OS identities and ACLs must enforce the sole-writer map; the future adversarial checks are WRITER-01 through WRITER-10 in the matrix.

**[DESIGN] The cost of the split, stated plainly.** Cross-file foreign keys are not enforceable. Integrity rests on three mechanisms: a reference check at write time (`SELECT 1` against the attached file in the same statement sequence), idempotent replay from the audit log, and a nightly orphan report naming any learning row whose evidence id, decision id or audit seq is missing. A failed cross-file write is not a correctness problem because learning is replayable; a missing row shows as lag, never as silence.

**[DESIGN] Migration.** `core.db` keeps `PRAGMA user_version` as its ledger (8 to 9, additive); `evidence.db` and `learning.db` start at version 1 under the same migration discipline. A v0.4.0 binary reading `core.db` must still work: it knows nothing of the other two files and needs nothing from them.

### 5.1.1 Enforceable writer topology (design; target deployment blocked)

**[DESIGN]** Each SQLite file has one designated writer process. OS identities and directory/file ACLs are the enforcement boundary; SQLite authorizers and lock files are defence in depth only. If the target OS cannot give the designated writer exclusive write access to its database and WAL/SHM/parent directory, that deployment is blocked. A same-identity mode is not an acceptable production substitute.

| Process | `core.db` | `evidence.db` | `learning.db` |
|---|---|---|---|
| `apex-gate` | Sole writer | Read-only | Read-only |
| `apex-sealer` | Read-only | Sole writer | Read-only |
| `apex-learn` | Read-only | Read-only | Sole writer |
| `apex-research` | Read-only/job submitter | Read-only | Read-only; submit jobs to `apex-learn` |
| API/dashboard | Read-only | Read-only | Read-only |
| Backup coordinator | controlled snapshot interface only | controlled snapshot interface only | controlled snapshot interface only |

The writer account owns its database, WAL/SHM files, and required directory permissions. Other services have read access only. A separately authenticated job queue lets research submit immutable job requests; only `apex-learn` validates and writes resulting learning records. The backup coordinator requests a coordinated fence and uses the SQLite backup API; it does not receive ordinary writable database permissions.

**Startup protocol:** verify configured OS identity and expected path ownership/mode; acquire an exclusive process lock in a directory writable only by that role; verify host boot identity and process identity; open only the designated database writable, with read-only flags for others; record a canary; refuse startup on permission mismatch, existing live owner, duplicate service, uncertain lock state, unexpected writable descriptor, or unsupported filesystem semantics. Lock is held for process lifetime. A lock is never removed solely because a PID is absent: verify host/boot identity and process identity, then require controlled recovery if ownership remains uncertain. PID reuse, host restart and crash recovery are explicit test cases. OS permissions prevent unauthorized writable opens; a canary detects configuration/state drift but is not the security boundary.

Research has no writable database role. The earlier lock-file serialization proposal and same-OS-identity fallback are withdrawn. This topology is a design only and remains unimplemented/unverified.


### 5.1.2 Broker-date authority and sticky daily locks (Revision 4.3)

**[DESIGN — NOT IMPLEMENTED OR VERIFIED]** A date string supplied by a caller is never sufficient to roll risk state. The accepted broker trading date must be derived by the evidence verifier from a current broker-server timestamp plus a separately verified server timezone/UTC-offset rule, with broker identity and account bound to the same capture. The verifier persists the accepted timestamp, date, offset evidence ID, source sequence/high-water mark and timezone-rule version. Host wall clock alone and caller rollover references are not date authority.

Accept same-date refreshes only when source timestamp and sequence are monotonic and within the configured freshness/future-skew window. A date may advance only when fresh evidence crosses the documented broker rollover boundary; it must not skip an expected trading date or exceed **seven calendar days** (the v0.4.0 maximum guard). Weekend/holiday gaps require a versioned broker trading-calendar source and complete fresh boundary evidence; absent or conflicting calendar evidence refuses rollover, even within seven days. Reject duplicate sequence with changed payload, stale or out-of-order timestamps, future timestamps, rollback, impossible offset/DST changes, unexplained date skips, and disagreement between independently captured server time/date surfaces. A caller cannot reset a lock by choosing a future date or supplying an authorization string.

Persist the lock, denominator, date evidence ID and accepted sequence atomically in `core.db`. Restart restores the last accepted broker date and sticky lock before decisions; startup requires a fresh capture that is same-date or validly later. If trusted rollover cannot be proven, keep the prior lock active and refuse new entries. Each broker date has one archived state; rollover cannot clear a lock until the next date is independently established. The v0.4.0 code currently accepts caller-supplied `broker_date` and optional `rollover_authorization`; this is a trust-boundary implementation blocker, not solved by documentation.

### 5.1.3 Memory A-E mapped to tables (unchanged)

[Content from part2.md §5.2 moved here for completeness]

### 5.1.3 Retention and volume (unchanged)

[Content from part2.md §5.3 moved here for completeness]

### 5.1.4 Restart and recovery semantics (unchanged)

[Content from part2.md §5.4 moved here for completeness]

### 5.5 Write budgets and measured latency

**[DESIGN]** There is no hard wall-clock lock-hold promise. Progress handlers count SQLite VM operations only and cannot bound filesystem I/O or `fsync`. Future target-host measurements must record p50/p95/p99/maximum observed, sample size, hardware, OS/filesystem, SQLite version, database size, WAL state and load. Owner-approved deadlines fail closed for new entries when exceeded. No target values are asserted before measurement.

### 5.6 Risk isolation

The gate writes only `core.db` and commits its audit row in the same transaction as a reservation. Learning and research do not write in the gate frame. Contention, audit failure or uncertain ownership refuses new entries. These controls describe future architecture, not the current code.

### 5.7 Research write handling

Research submits immutable idempotent jobs; `apex-learn` alone validates and writes learning state. Failure leaves the candidate unchanged and visible as pending/failed. See part2 §5.7.

### 5.8 Backup and recovery — staged generation and single-pointer publication

**[DESIGN]** Backup/recovery is proposed architecture and has not been implemented or drilled. Three independent SQLite snapshots are not automatically one cross-database transaction. The protocol therefore pauses all three designated writers at a coordinated logical sequence, captures a shared epoch, and publishes only a fully verified immutable generation.

#### 5.8.1 Backup generation protocol

1. Acquire backup-coordinator lease and request a fence from gate, sealer, and learning writer. Stop new decisions/writes; drain current transactions. If any writer fails to acknowledge within the configured objective, abandon the generation, release the fence, and publish nothing.
2. Record the shared generation ID, audit/evidence/projection sequence numbers, schema versions and derivation version in coordinator memory and a temporary external journal. Do not write a digest-bearing manifest into the database files being hashed.
3. Use SQLite's backup API to copy `core.db`, `evidence.db`, and `learning.db` into a new staging directory. Keep the fence until all snapshots complete so they correspond to the recorded logical epoch.
4. Validate each staged database (`integrity_check`, schema, chain head, expected sequence/generation metadata). Reject a partial or mismatched set.
5. Flush each database file and the staging directory using the supported OS durability calls. Compute each file's SHA-256 after its bytes are final.
6. Write canonical UTF-8 JSON manifest bytes with lexicographically ordered keys, normalized strings (Unicode NFC), integer numbers only, explicit `null`, no insignificant whitespace, and no self-digest or authentication fields in the hashed payload. It contains generation ID, epoch, schemas, derivation version, timestamp, source identities, file names/sizes/hashes, chain-verification status, and projection digest.
7. Compute `manifest_digest = SHA-256(canonical_payload_bytes)`. Authenticate the digest with HMAC-SHA-256 using a separately stored key identified by `key_id`; do not store the secret beside the backup. Store digest/HMAC in an envelope outside the canonical payload. Flush manifest, envelope and staging directory.
8. Atomically rename the completed staging directory to its immutable generation name on the same filesystem, flush the parent directory, then publish one small active-generation pointer using write-temp, flush, atomic replace and parent-directory flush. Only then mark the generation available and resume writers.

Any crash before pointer publication leaves an unpublished staging/orphan generation that startup ignores. Any failed verification deletes or quarantines the staging set; a failed backup does not roll back or corrupt live databases. Writers resume after successful snapshot completion even if later hashing/publication fails, with no generation advertised. There are no sequential marker writes into the three source databases and no digest cycle.

#### 5.8.2 Manifest and digest definition

The file hashes cover the finalized database bytes, independently. The canonical manifest payload contains those per-file hashes; its digest is calculated over the canonical payload without the digest/HMAC fields. The HMAC authenticates the manifest digest and `key_id`. Verification order: parse strict schema; reserialize canonically and require byte equality; check manifest digest; verify HMAC with the identified protected key; check each size and per-file SHA-256; then open databases read-only for integrity/schema/epoch/chain checks. Any missing key, malformed encoding, hash mismatch or unsupported algorithm fails closed. A projection digest covers a versioned canonical row encoding, with explicit table order, primary-key order, type tags, UTF-8 and null encoding; it is not a hash of ambiguous concatenated SQL text.

#### 5.8.3 Crash-safe restore publication

1. Stop all writers and verify shutdown; never restore while a process may retain a database descriptor.
2. Create a fresh versioned restore directory on the target filesystem. Copy all three files and manifest; verify manifest digest/HMAC, file hashes/sizes, same generation/epoch, schema versions, integrity checks, audit/evidence chains and derivation version.
3. Rebuild or verify the learning projection from the pinned derivation version and source evidence; require its canonical projection digest to match. If any evidence or code is missing, refuse publication.
4. Flush every staged file and directory. Write a new active-pointer record to a temporary file, flush it, atomically replace the single pointer, then flush its parent directory. At startup, open only the generation named by a valid pointer after rechecking its manifest and files.
5. Keep the prior generation intact until the new generation has passed startup validation and an operator-approved recovery record is durable. Rollback changes the pointer to a previously verified complete generation, never three separate database renames.

Crash during staging or validation leaves the old pointer active. Crash before pointer replacement leaves the old generation active. Crash after pointer replacement uses the new pointer only if it and the generation validate; otherwise startup refuses service and requires controlled recovery. Mixed generations are always refused. This publication design assumes same-filesystem atomic rename of one pointer plus file and directory flush semantics that the target filesystem actually provides. If those assumptions cannot be verified, startup/restore publication is blocked; no cross-platform atomicity guarantee is claimed.

#### 5.8.4 Replay, retention and future drills

Projection rebuild uses a pinned immutable derivation version. Non-deterministic output, unavailable code, missing evidence or digest mismatch prevents publication. Keep the derivation artifact with the generation under the backup retention policy. Retention remains a design decision (48 hourly, 14 daily, 8 weekly); destination must be a separate volume/host and must be verified before use.

`FUTURE_ARCHITECTURE_TEST_MATRIX.md` specifies backup crashes at each phase, partial marker equivalents, missing/corrupt files, generation/hash/HMAC mismatches, staging/pointer crashes, flush failure, duplicate replay, missing evidence, wrong projection digest and full deterministic rebuild. All are `[REQUIRED — NOT EXECUTED]`.


## 9. Strategy research robustness

**[DESIGN]** Review finding 6. Revision 1's pipeline had gates but no defence against the two failure modes that actually kill research programmes: **selection bias** (many candidates tried, the best one reported) and **holdout contamination** (the "unseen" data was seen). Both are now structural.

### 9.1 The trial registry

**[DESIGN]** Every candidate attempt is recorded in `trial_registry` at creation, before a result exists: hypothesis, rules hash, parameter set, dataset id, parent trial if derived, timestamp. Abandoned and crashed trials stay in the registry with a status. Derived searches (grids, stochastic search, ML sweeps) register one row per *configuration evaluated*, not one per family.

This gives the correction in §9.2 its denominator. A pipeline that cannot state how many things it tried cannot correct for trying them.

### 9.2 Multiple-testing and selection-bias controls

| Control | Rule | Refuses when |
|---|---|---|
| Trial count disclosed | every validation report states N = trials in the family | N missing, or N smaller than the registry count |
| Deflated significance | the reported Sharpe is deflated for N and for track length; the deflated value, not the raw one, is gated | deflated Sharpe below the owner-set hurdle |
| Family-wise correction | when selecting the best of N, the acceptance threshold tightens with N (Bonferroni-Holm across the family) | best-of-N accepted at the single-test threshold |
| Selection on OOS is disqualifying | choosing among candidates by OOS performance consumes OOS; the chosen candidate must then pass walk-forward and holdout | OOS used for ranking becomes the evidence for acceptance |
| Every rejection recorded | rejected candidates stay visible with reasons | a rejection disappears from the Laboratory |
| Re-run disclosure | a re-run with changed code or data counts as a new trial | re-runs are merged into one registry row |

**[DESIGN]** The registry is the control, not the statistic. A deflated Sharpe computed from an under-reported N is worse than no correction, because it looks rigorous.

### 9.3 Untouched final holdout

**[DESIGN]** A holdout is sealed by construction, not by discipline:

1. The holdout window is fixed **before** any candidate is written, chosen by calendar position, and its dataset id is recorded with a sealed row count and checksum.
2. The tuning process has no read path to those rows: the dataset loader refuses a range that intersects the holdout, and the research authorizer denies `SELECT` on holdout partitions.
3. Access is a logged event in `holdout_access`: who, when, candidate version hash, purpose. A second access for the same candidate family requires a new family id and a written justification.
4. The holdout is evaluated **once** per candidate family, after walk-forward, and its result is final. A failure is a rejection, not a prompt to re-tune.
5. Shadow validation follows holdout, not the reverse — live data must not become the tuning set by accident.

**[ASSUMPTION]** Whether enough history exists for a holdout that is both untouched and long enough to be statistically meaningful is unknown until the dataset is assembled (B-10). If it does not, the honest outcome is a smaller universe or a later start date, not a shorter holdout.

### 9.4 Minimum trade samples

| Requirement | Proposed minimum | Rationale |
|---|---|---|
| Trades in backtest | 200 | below this, expectancy confidence intervals span zero for realistic edges |
| Trades in out-of-sample | 60 | enough for a directional read, not enough to tune on |
| Trades per walk-forward fold | 30 | below this the fold measures noise |
| Walk-forward folds | 5 | fewer folds cannot distinguish a stable edge from a lucky one |
| Trades per regime reported | 30 | a regime claim with fewer is labelled indicative only |
| Shadow-validation trades | 40, or 4 weeks of live signals | whichever comes first, recorded either way |

**[DESIGN]** These are defaults, and D-6 assigns the final numbers to the owner. The design rule is that they are **stated before results are seen** and stored with the candidate, so a threshold cannot be lowered after a near miss.

### 9.5 Regime-specific robustness

**[DESIGN]** A single aggregate statistic hides the case that matters: a strategy profitable in trend and ruinous in range, with a positive total. The pipeline therefore computes, per regime and per symbol: trade count, expectancy, win rate, profit factor, max drawdown, and the worst rolling window. Gates are:

1. **Worst-regime gate:** the worst regime must not be catastrophic — expectancy above the owner-set floor, or the strategy must declare and honour a regime filter.
2. **Degradation ratio:** regime-best to regime-worst expectancy ratio bounded; a strategy that only works in one regime must say so and be evaluated with that filter in place.
3. **Regime coverage:** a strategy declaring N regimes must show the minimum sample in each, or the claim is downgraded to "unproven in regime X".
4. **Regime drift:** the regime classifier version is part of the dataset id; a classifier change re-runs the analysis rather than reinterpreting old labels.

**[DESIGN] Ambiguity stratification.** Every validation report states the fraction of trades whose exit was ambiguity-flagged (§8.4) and gives two figures: the flagged treatment and a **worst-case variant** in which every ambiguous exit is a loss. The acceptance gate uses the worst-case figure, so a candidate cannot pass by being lucky in the trades the evidence could not resolve.

### 9.6 Parameter sensitivity

| Test | Method | Refuses when |
|---|---|---|
| Neighbourhood probe | perturb each numeric parameter by ±10% and ±20%, evaluate the full grid | median neighbourhood expectancy <= 0 |
| Plateau requirement | the chosen point must sit on a plateau, not a spike: neighbourhood performance within a stated fraction of the chosen point | the point is an isolated maximum: neighbours collapse |
| Cliff detection | a step change in performance across a small parameter change | any neighbour loses more than the stated fraction of expectancy |
| Fold stability | chosen parameters compared across walk-forward folds | parameters jump between folds beyond the drift bound |
| Dimension count | number of tuned parameters counted and disclosed | more tuned parameters than the sample can support (rule of thumb: >= 20 trades per tuned parameter) |

**[DESIGN]** Sensitivity analysis is the cheapest defence against a curve-fit and the one most often skipped, because a plateau is less exciting than a spike. It is a gate here, not a report.

### 9.7 What research still cannot promise

**[DESIGN]** It cannot promise the edge persists after approval; that is what quarantine is for. It cannot promise the broker's future spread and slippage resemble the historical ones; §8's conservative fills bound the optimism but do not eliminate it. And it cannot make a small sample large — it can only refuse to call it evidence.

---

## 10. Dashboard wireframe

### 10.1 Shell

**[DESIGN]** Desktop-first, one persistent rail, one status bar that never lies. Wireframe, not visual design. Review finding 3 and 5 surface here: learning lag, backup age, fill model and the hold queue are first-class, not hidden in a settings page.

```
 ILLUSTRATIVE WIREFRAME -- SAMPLE VALUES ONLY
 every price, account id and timestamp below is a placeholder
 production shows NO VERIFIED DATA until XM Demo evidence is verified
 APEX-1M . SHADOW_SIM . demo 51234567 (illustrative) . no order route
 schema 9 . last audit 13:41:02 (illustrative) . fill model FM-1.0
 ----------------------------------------------------------------------------
 NAV                 MARKET         XAU 2412.55/2412.73  sp 0.18   2.1s
 Overview            (3 symbols)    BTC 61240.0/61240.8  sp 0.80   2.4s
 Live Market                        ETH  3010.10/3010.44 sp 0.34   1.9s
 Account
 APEX Intelligence   EVIDENCE       capture ev_01J9F...   verified
 Virtual Positions                  comments L1 . clock offset +0.4s
 Trade Journal       DATE           2026-11-24 broker . verified ev_01J9G...
 Learning Memory     RISK DAY       daily 0.31/0.50 %   loss 0.00/2.00 %
 Strategy Lab                       trades 2/5  streak 0/3  cooldown none
 Risk Monitor        SLOT           empty . 1 of 1 available
 Reports             LEARNING       lag 0 s . queue 0 . projection current
 System Health       BACKUP         last good 13:30 . verified . 11 min ago
 Audit History
                     SIGNAL         XAUUSD BUY . trend-follow v3.2.1
                                    regime trend . confidence 0.71
                                    approved -> virtual pos_7f3 . no order sent
                     OPEN           pos_7f3 long 0.02 @ 2412.73
                                    SL 2408.10  TP 2419.40  uPL +0.42 %
                     FILL MODEL     stops fill at first price beyond level
                                    TP credited at level only
                     COST MODEL     executable prices + incremental cost reserve (evidence status required)
                     WARN           none

                     HOLD QUEUE (0)
                     empty -- ATTRIBUTION_AMBIGUOUS and
                     RECONCILIATION_IMPOSSIBLE appear here, never as a toast
```

### 10.1.1 Production first-run state

**[DESIGN]** This is what production shows before any real XM Demo evidence has been verified — the state of every deployment at first start, and the state this document's own wireframe is not allowed to imitate with real-looking numbers.

```
 APEX-1M . SHADOW_SIM . account not verified . no order route
 schema 9 . audit chain: not started . fill model FM-1.0
 ----------------------------------------------------------------------------
 NAV                 MARKET         NO VERIFIED DATA
 Overview            (0 symbols)    XAU  --      BTC  --      ETH  --
 Live Market
 Account             EVIDENCE       none . capability matrix not probed
 APEX Intelligence                  comments -- . clock offset --
 Virtual Positions   DATE           UNVERIFIED
 Trade Journal       RISK DAY       daily --/0.50 %   loss --/2.00 %
 Learning Memory     SLOT           empty . 1 of 1 available
 Strategy Lab        LEARNING       empty . projection not built
 Risk Monitor        BACKUP         none . no verified backup yet
 Reports
 System Health       SIGNAL         none . waiting for verified evidence
 Audit History
                     FILL MODEL     FM-1.0 . ambiguity rules active
                     COST MODEL     basis E . allowance not established
                     COST BOUND     no evidence . entries refused
                     WARN           no verified market data
```

**[DESIGN]** Three properties are deliberate: no number is invented to fill space, no section shows a zero where the truth is unknown, and the reason (`not probed`, `unverified`, `empty`, `not established`) sits next to the absence. The cost line names the **basis** and the **allowance kind** — `executable prices` plus separately identified, supported incremental reserves — precisely so a reader cannot mistake a sampled allowance for a guaranteed ceiling (§6.10.4).

**[DESIGN]** Four rules the layout encodes:
1. **Data age is in the header, not a settings page.** Prices without their age invite a stale quote to be read as live.
2. **The broker date carries its evidence id.** The date is a risk input; the visible handle is what makes it auditable from the screen.
3. **"No order sent" sits next to the approval.** The most likely misreading of this product is that an approval places a trade.
4. **Degradation is visible where it happens.** Learning lag, backup age and fill model are on the first screen, because they change how the numbers above them should be read.

### 10.2 The twelve sections

| # | Section | Primary content | Explicit empty/refusal state |
|---:|---|---|---|
| 1 | **Overview** | connection, freshness, three symbols, regime, latest signal, approval, open position, daily P&L, drawdown, streak, cooldown, learning lag, backup age | "no verified data" replaces every number, never a dash |
| 2 | **Live Market Monitor** | bid/ask/spread per symbol, tick age, M1 chart with EMA20/50, VWAP, ATR band, session and time-to-close | chart hidden if bar incomplete; spread shown with its capture age |
| 3 | **Account Monitor** | balance, equity, free/used margin, currency, margin mode, trade mode, floating P&L, snapshots as captured | field shows `unknown` where the broker does not expose it (commission, swap) |
| 4 | **APEX Intelligence** | per-symbol signal, regime, confidence and its components, supporting indicators, reason for WAIT or rejection | "no signal — reason" is a valid, non-error state |
| 5 | **Virtual Positions** | id, symbol, side, volume, entry, SL/TP, excursions, assumed fill price and flags, unrealised net, lineage to signal | `manual_hold` card for held positions; gap flags shown on the row |
| 6 | **Trade Journal** | chronological trades, gross and each signed component, net or `component unknown`, exit reason, fill flags, MFE/MAE, regime at entry and exit | unknown component never rendered as zero |
| 7 | **Learning Memory** | memory counts A-E, recent mistakes by class, regime performance, data-quality events, projection staleness | "insufficient sample" instead of a percentage; "projection stale to seq N" |
| 8 | **Strategy Laboratory** | candidate funnel, trial count per family, comparison table, validation detail, holdout status, hypotheses | rejected candidates remain visible with reasons; "holdout used" shown as consumed |
| 9 | **Risk Monitor** | the seven limits as meters against caps, consumption, cooldown timer, lock state | lock shown as locked with the date that owns it |
| 10 | **Reports** | export list, filters, package builder, manifest digest, last package verification | package refuses to build if a required section is empty |
| 11 | **System Health** | connection, freshness, capture stability, storage integrity, learning queue and lag, write-budget breaches, backup status and last verified restore, capability matrix (§6.2) | unprobed capability shown as `not proven`, not green |
| 12 | **Audit History** | chained events: decisions, rejections, transitions, substitution refusals, releases, key events, restore epochs, holdout access | chain-verification result shown, including "tail unanchored" |

**[DESIGN]** Every section is fed by the read-only API. No section has a control that changes state; the only writes in the product are made by the core, from verified evidence.

---

## 11. Report export specification

### 11.1 Format contract

| Format | Use | Guarantees |
|---|---|---|
| **CSV** | analysis in spreadsheets; one file per dataset | UTF-8, RFC 4180, header row, ISO-8601 UTC timestamps, no locale formatting, no merged cells |
| **JSON** | machine review, reproducibility | versioned schema, stable key order, explicit `null` for unknown (never 0), strings where precision matters |
| **PDF** | human and independent review | rendered from stored data only, every table carries its row count and query window, unknown values printed as `unknown` |

**[DESIGN]** CSV and JSON are generated from the same query objects as the PDF, so a discrepancy is a bug rather than two implementations drifting.

### 11.2 The fourteen exports

| # | Export | Grain | Key columns |
|---:|---|---|---|
| 1 | Market data and M1 candles | symbol x timeframe x bar | ts, o/h/l/c, tick_volume, spread, complete flag, evidence id |
| 2 | Indicators and signals | signal | ts, symbol, strategy, version hash, side, regime, indicator set, confidence and components |
| 3 | Risk decisions | decision | proposal id, verdict, reason code, limit consumed, reservation id, evidence id, **`cost_basis`, `cost_bound_id`, `allowance_kind`, `allowance_value_acc`, conversion rate id and `rate_ts`** |
| 4 | Virtual trade journal | virtual trade | ids, trigger and fill price, deviation, fill and ambiguity flags, gap duration, cost bound id, cost basis, each component **in its native unit and in account currency**, `planned_cost_reserve_A` (not a guaranteed maximum), gross, commission, swap, fees, slippage, net or `component unknown`, exit reason |
| 5 | Virtual position history | position | state timeline, SL/TP events, MFE/MAE, held reasons, fill-model version |
| 6 | Account snapshots | capture | balance, equity, margin, free margin, floating P&L, mode, capture window |
| 7 | Drawdown and performance | broker day | day-start equity, realised, floating, peak, drawdown %, lock events |
| 8 | Learning history | memory record | class, subject, evidence refs, sample size, first/last seen, projection seq |
| 9 | Strategy candidates | candidate | hypothesis, rules hash, params, assets, regimes, state, rejection reason, trial family |
| 10 | Strategy comparison | strategy version | trades, win rate, net, expectancy, profit factor, max DD, avg R:R, per regime |
| 11 | Validation results | run | dataset id, split boundaries, folds, per-fold metrics, deflated Sharpe, N trials, holdout result, engine contract and fill-model versions |
| 12 | Data-quality events | event | kind, symbol, detail, window, resolution, verified-vs-exposed status |
| 13 | Connection and system errors | event | component, error class, first/last occurrence, count, resolution |
| 14 | Complete audit events | audit row | seq, event, intent, payload digest, signature, prev signature |

### 11.3 Consolidated review package

**[DESIGN]** One action produces a directory, then a single archive:

```
review-package-<date>-<seq>/
  MANIFEST.sha256          # every file below, plus sizes and counts
  README.txt               # how to read the package, what it does NOT prove
  00-identity.json         # project version, engine contract, schema, mode, magic
  01-environment.json      # broker server, account currency, terminal build,
                           # capability matrix, fill model
  02-market/               # candles, ticks-of-record, observations (bounded)
  03-strategies/           # configs, version hashes, hypotheses
  04-signals/              # signal history with indicator snapshots
  05-risk/                 # decisions, rejections, reason codes
  06-trades/               # journal, position history, components, fill flags
  07-learning/             # insights with sample sizes and evidence refs
  08-validation/           # backtest, OOS, walk-forward, holdout result
  09-trials/               # trial registry, holdout access log
  10-system/               # data quality, errors, health, backup and restore log
  11-audit/                # audit export + chain verification result
  LIMITATIONS.txt          # known gaps, unproven capabilities, sample sizes,
                           # learning lag window, virtual-fill caveats,
                           # statistical (non-maximum) cost allowances and
                           # the quantile, confidence and window behind each
```

**[DESIGN]** Package rules:
1. **Manifest first.** `MANIFEST.sha256` covers every file; the builder rejects the archive if any file is missing from it.
2. **Identity before data.** A reviewer can tell which build, schema, fill model and mode produced the numbers without reading a table.
3. **Limitations travel with the data.** `LIMITATIONS.txt` is generated from the same capability matrix the health panel shows.
4. **Filters recorded.** The package stores the date range, symbol set, strategy filter and — where relevant — the learning lag window.
5. **Refuses to build when empty.** A package missing market data, trades or audit records is not produced; an empty section would read as "nothing happened" rather than "nothing was captured".
6. **Trials travel with validations.** A validation result without its trial registry entry is not exportable, so a reader cannot see a deflated statistic without the count that deflated it.

### 11.4 Sensitive-data exclusion

**[DESIGN]** Excluded by construction: passwords, tokens, private keys, session cookies, account holder identity, address, email, phone, and any field not on an allowlist. The exporter writes **named columns**, so a new sensitive column added later cannot leak by default.

**[DESIGN]** Two further redactions: the account login is reduced to a stable hash plus the last three digits in PDF output, and the broker server name is retained (needed to interpret the data) while the account holder's name is never stored.

---

## 12. Security and test plan

### 12.1 Threats the product adds

**[DESIGN]** Sixteen threats: nine from revisions 1-3, three added by the revision-3 review's successors, and four added by revision 4.

| ID | Threat | Why it is new | Control |
|---|---|---|---|
| P-T1 | Dashboard or API becomes a write path | a browser-reachable service beside a risk gate | loopback-only, read-only API, no mutating verb, CSRF and Origin checks, token-auth refused on non-loopback bind |
| P-T2 | Research path perturbs live decisions | research output may affect decisions | research is read-only, submits jobs to `apex-learn`; OS permissions deny database writes |
| P-T3 | ML silently redefines a strategy | §9 forbids it | versions insert-only; proposal enters at `RESEARCH`; hash covers rules, params, indicators, dataset, fill model |
| P-T4 | Export leaks a secret | the package is meant to be shared | column allowlist; token-shaped-string scan before archiving |
| P-T5 | "Learning" launders a data-quality bug into a permanent belief | memory is durable and self-reinforcing | every insight carries sample size and evidence refs; `NONE`-fidelity captures excluded; a bad capture can be marked and its derived rows excluded by query |
| **P-T6** | **Evidence substitution between verification and use** | **verification and decision were separate hops** | **R1-R6 of §4.4; refusals audited and counted; future implementation tests required, not executed** |
| **P-T7** | **Learning or research write starves the risk gate** | **shared file, unbounded writers** | **separate databases, OS-enforced single writer per database, read-only research job submission; future writer-isolation tests** |
| **P-T8** | **Research bias: p-hacking, best-of-N, holdout reuse** | **statistical rather than code-level** | **trial registry, deflated Sharpe, sealed holdout with access log, minimum samples and sensitivity gates; future implementation tests required, not executed** |
| **P-T9** | **Optimistic virtual fills inflate every metric** | **simulator is the measuring instrument** | **gap-through-stop, favourable-gap conservatism, same-bar stop-first, flags recorded and stratified; future implementation tests required, not executed** |
| **P-T10** | **A writer monopolises the store and the gate waits** | **one file, several writers — the revision-2 design** | **three files with OS-enforced sole writers, measured latency objectives and fail-closed gate behavior; future tests** |
| **P-T11** | **Approval on an unverified cost** | **costs were estimated rather than evidenced** | **§6.10 evidence refusal and breach rule; COST-13 through COST-18 and STAT-01 through STAT-06 are future tests, not executed** |
| **P-T12** | **Approval without a durable audit record** | **the audit write can fail after a decision is formed** | **single-transaction commit, blocking on audit failure and startup invariant check; future implementation tests required, not executed** |
| **P-T13** | **A price path fabricated from two samples** | **sparse ticks look like a complete series** | **path claims require contiguous verified ticks; stop-first with recorded flags and worst-case variant; future implementation tests required, not executed** |
| **P-T14** | **A non-designated process writes a protected database** | **advisory locks and connection authorizers cannot constrain a rogue writable file handle** | **separate OS identities and ACLs deny write access to database/WAL/SHM paths; startup refuses uncertainty; future writer tests** |
| **P-T15** | **A cost approval built on mixed units or double-counted spread** | **components can carry unlike units and price bases** | **unit-tagged amounts, one selected price-risk method, cost-inclusion matrix, `COST_MODEL_MISMATCH` refusal; COST-01 through COST-18 are future tests, not executed** |
| **P-T16** | **A sampled quantile read as a guaranteed maximum, so a tail loss is mistaken for a defect-free trade** | **a sample statistic does not guarantee future coverage** | **empirical estimator with uncertainty and sample limits; fail closed when unsupported; any breach above 1x suspends, >2x escalates; future statistical tests** |
| **P-T17** | **A backup set mixes database generations or cannot be published safely** | **three independent files have no cross-file transaction** | **coordinated snapshot, canonical external manifest, per-file hashes/HMAC, staged restore and one atomic active-generation pointer; future recovery tests** |

### 12.2 Inherited guarantees that must not regress

**[VERIFIED]** These exist in v0.4.0 and are green today (247 tests). Each must remain covered after the interface change:

- 0.5% per-trade cap including spread, slippage and estimated costs; both 2.0% daily locks; one position; five trades per broker day; three-loss cooldown; 0.20 spread guard; mandatory SL/TP on the tick grid; minimum-volume rejection.
- Monotonic reservation states; dispatched claims never released by time; evidence-gated release.
- Broker-date rollover with weekend-only unauthorised gaps, day-start denominator bands, lossless archive.
- Deal-component reconciliation `net = gross + commission + swap + fees + slippage`, with NULL for unknown.
- Chained HMAC audit with update/delete triggers.

**[DESIGN]** The one intentional behaviour change is the input boundary: snapshots become verified handles. Risk semantics must be provably identical afterwards — the existing suite is the oracle, and an adapter satisfies the same cases through sealed envelopes.

### 12.3 Static and structural proofs

| Proof | Method | Stage |
|---|---|---|
| No order route | grep for `OrderSend\|OrderModify\|OrderClose\|OrderSendAsync\|OrderDelete\|WebRequest\|SendFTP`; must return nothing outside fixtures asserting absence | B, re-run every stage |
| No synthetic data in production paths | no `random`, no `faker`, no constant price table outside `tests/`; a test asserts the adapter imports neither | B |
| No hardcoded economics | no numeric contract size, tick value or volume step literal in `app/`; all from evidence | B |
| No caller-supplied snapshot | no public function accepts equity, positions or costs as parameters | C |
| No payload parameter | the evidence API accepts ids only; `verify_and_bind` takes `(evidence_id, conn)` and nothing else | C |
| No learning write in the gate trace | statement-level trace assertion: zero learning statements inside the gate frame | D |
| No approval without audit | reservation and audit row are inserted in one transaction; a test disables the audit insert and asserts the reservation also fails | C |
| No cost estimate path | no default bound or commission constant in `app/`; every approval names a `cost_bound_id` | C |
| Learning cannot write `core.db` | opening `core.db` writable outside the gate raises; authorizer test | D |
| One writer per file, mechanically | each process takes an exclusive OS lock on `<db>.writer-lock` for its lifetime; a second opener refuses to start; canary `writer_id` is single-valued per epoch | B, re-run every stage |
| Authorizer is not load-bearing | the ownership tests pass with the authorizer disabled, proving the lock and permissions carry the guarantee | B |
| No quantile presented as a maximum | every bound record carries `bound_kind` (contractual or statistical); a statistical record without `q`, `confidence`, `n` and window fails schema validation; export text never renders "max" for a statistical component | C |
| No double-counted spread | a decision under basis E with a non-zero entry-spread term is rejected at construction; the worked example of §6.10.3 is a fixture asserted to the cent | C |
| Cost components are unit-tagged | constructing a money value from a price-unit value raises; adding two values of different currencies raises | C |
| Backup set is one generation | the restore tool refuses a set whose three epoch markers differ; a test feeds a mixed set | F |
| Loopback only | API binds `127.0.0.1`; binding `0.0.0.0` raises at start | F |
| Export redaction | scan each generated file for key/token patterns and account identifiers | F |

### 12.4 Future architecture test plan

The detailed test specifications are in `FUTURE_ARCHITECTURE_TEST_MATRIX.md`. Every row there is `[REQUIRED — NOT EXECUTED]`; none is represented as an existing passing v0.4.0 test. The current candidate's unchanged tests are separately reported in `TEST_REPORT.md`. No stage gate may treat a design test as passed without retained execution output and evidence artifacts.

### 12.5 Future stage acceptance gates

All gates below are future requirements. No stage is claimed complete by this package. Architecture tests use the IDs in `FUTURE_ARCHITECTURE_TEST_MATRIX.md` and remain `[REQUIRED — NOT EXECUTED]` until the implementation is separately authorized and the evidence is retained.

| Stage | Acceptance evidence required before future completion |
|---|---|
| A | Independent review and dated owner decision for G1; decision records and accepted conditions. G1 is currently blocked. |
| B | Authorized read-only capability probe; broker metadata/economics evidence; no live order path; target process identities selected. |
| C | Cost fixtures and cost-bound tests pass; broker-specific cost evidence is current; the 0.5% pre-trade budget check remains fail-closed. |
| D | OS writer-isolation tests pass; target-host latency measurements and approved objectives; research read-only job flow demonstrated. |
| E | Statistical policy, suspension persistence/reactivation, holdout access and selection-bias controls pass with retained datasets and reports. |
| F | Backup/restore crash matrix passes on verified filesystem; generation publication/rollback and deterministic projection rebuild are demonstrated; restore drill recorded. | 

---

## 13. Stage-by-stage implementation estimate

**[ASSUMPTION]** Engineering estimates, not commitments. They assume one senior engineer, the existing suite as regression oracle, G2 open at Stage B's start, and reviews in parallel rather than serial. They exclude review latency, broker-side waiting and rework, historically the dominant schedule risk here. The total has risen at each revision because each review turned an intention into a gate: revision 3 adds storage separation, cost-evidence collection and the fault-injection suite.

| Stage | Scope | Estimate (eng-days) | Chief risk |
|---|---|---:|---|
| **A** | approval package, interface changes, design (this document) | 6-8 | approval is external; rework follows findings |
| **B** | read-only adapter, capability probe, semantics probes, symbol discovery, capture windows, market store, data quality, **cost-evidence collection**, **process identities and writer locks** | 13-17 | every capability unproven until probed (§6.2); cost evidence takes time to accumulate |
| **C** | indicators, regime, signals, verified-evidence gate, **normalized cost allowance and sizing**, virtual executor with fill model, journal | 18-24 | risk semantics must survive the interface change exactly; the dimensional model is easy to get subtly wrong |
| **D** | storage split, learning schema, memory A-E, work budgets, writer ownership, mistakes, backfill, **deterministic replay and projection digest**, backup and restore drill | 16-21 | isolation and replay bugs appear only under load or after a restore |
| **E** | candidate generation, trial registry, backtest, OOS, walk-forward, holdout vault, sensitivity, **ambiguity worst-case variant**, shadow validation | 19-26 | bias controls are subtle and easy to fake |
| **F** | dashboard, API, 14 exports, package builder, health, recovery, **fenced backup epochs and fault-injection suite** | 19-26 | UI scope creep; crash, generation and audit-failure tests are unglamorous and easy to skip |
| - | **Total build (B-F)** | **85-114** | |

**[DESIGN]** Sequencing: B before C (no evidence, no decisions); D after C (memory needs real decisions); E parallel with D once B's dataset is stable; F last but not idle — the API contract can be written in C and stubbed read-only from the start. Stage E is where the product either has an edge or does not, and no amount of engineering time changes that answer — only the honesty of the measurement.

---

## 14. Blockers and decisions requiring project-owner approval

### 14.1 Authoritative blocker register

The only current blocker register is `MASTER_BLOCKER_REGISTER.md` (Revision 4.3). It contains 26 uniquely identified blockers with exact issue, status/severity, dependencies, objective evidence/closure criteria, owner and source. `PHASE_2_3_BLOCKERS.md` is a historical redirect. Earlier blocker numbers were reused across reports; those references are historical only. G1 remains **[BLOCKED]** and Phase 2.3 is **NOT AUTHORIZED**.

### 14.2 Decisions

| ID | Decision | Recommendation | Cost of the alternative |
|---|---|---|---|
| **D-1** | Select and approve an exact trust-architecture baseline | Supply the cited TA-001 revision 19 by hash or approve a replacement; independent review it; record the owner decision and binding conditions | the referenced revision/specification is absent, so its sections and conditions cannot be verified |
| **D-2** | Authorise a read-only XM diagnostic session | Yes — bounded, logged, no order route | Stage B cannot start; every broker fact stays an assumption |
| **D-3** | Dashboard stack | Server-rendered Python templates + HTMX over a loopback JSON API; no Node build chain | a SPA toolchain adds a build, a lockfile and a second runtime to a one-dependency project |
| **D-4** | PDF generation | A pure-Python writer fed from the same query objects | a browser-render dependency complicates deployment for one file format |
| **D-5** | Learning data scope at v0.5.0 | Real captures only; no synthetic rows in memory | seeded demo memory makes every insight untrustworthy |
| **D-6** | Validation thresholds (min trades, folds, drawdown envelope) | Owner sets them; defaults proposed in §9.4 | thresholds set by the engineer who wants a candidate to pass are not thresholds |
| **D-7** | Strategy approval authority | Owner only, named and dated per version | delegated approval contradicts §10 and §17 |
| **D-8** | Retention of ticks | 30-day rolling plus decision-adjacent forever (§5.3) | unlimited retention grows the store without aiding review |
| **D-9** | Whether a review package is shared outside the team | Owner decides per package | sharing is a disclosure decision, not an engineering one |
| **D-10** | Stage gate reviews | One independent review per stage, before the next begins | batching hides which change caused a regression |
| **D-11** | Backup destination and retention | Separate volume or host, 48 hourly / 14 daily / 8 weekly | same-disk backup fails exactly when needed |
| **D-12** | Fill-model conservatism | Stop-first on same-bar ambiguity; TP credited at level only; favourable gaps not credited | optimistic fills bias every metric upward and are invisible afterwards |
| **D-13** | Holdout and sample policy | Holdout fraction fixed before candidates; if history is insufficient, shrink the universe rather than the holdout | a short holdout is a test set in name only |
| **D-14** | Who may consume a holdout | Named owner or delegate, one access per candidate family, logged | open access makes the holdout part of the training set |
| **D-15** | Storage layout | **Three files mandatory** (`core.db`, `evidence.db`, `learning.db`); no single-file option is specified | one writer per file is enforced by OS permissions |
| **D-16** | Provisional cost bounds when slippage evidence is thin | **No provisional band.** Refuse entries; `RISK_ALLOWANCE_UNSUPPORTED` if the tolerance bound cannot be computed | a provisional number quietly becomes the number everyone trusts, and it consumes the same 0.5% cap as an evidenced one |
| **D-17** | Decision latency acceptance thresholds | Set only after target-host measurement, sample review and owner approval; fail closed on configured deadline | unmeasured fixed thresholds are not evidence |
| **D-18** | Ambiguity treatment in validation | Worst-case variant mandatory; ambiguous trades excluded from mistake learning | optimistic-only reporting hides exactly the uncertainty the flags exist to expose |
| **D-19** | Process identity model | Dedicated OS identities and ACLs enforce one writer per database; if unavailable, deployment is blocked | same-identity write access cannot enforce role isolation |
| **D-20** | Backup publication and retention | Coordinated snapshot, canonical external manifest, HMAC, staged restore, one active-generation pointer; target filesystem assumptions must be verified | individual renames of three files are not atomic as a group |
| **D-21** | Cost basis and the share of the 0.5% cap available to cost | Basis E (executable prices) mandatory; no separate spread term; the allowance consumes the same 0.5% cap as the stop distance, with no carve-out | a carve-out for costs silently raises the per-trade risk above 0.5% |
| **D-22** | Resumption after a cost breach | Never automatic. A new `cost_bound_id` from post-incident evidence plus a recorded human acknowledgement per symbol | a timer clears the suspension before the cause is understood, and the bound that failed is reused |

### 14.3 What this package does not claim

**[DESIGN]** It does not claim that the proposed components are built, that future architecture tests pass, that the broker offers any particular instrument or semantics, that the pipeline will find a profitable strategy, or that APEX-TA-001 revision 19 is present or approved. Revision 4.3 corrects the ETH arithmetic but leaves the trust, host, broker, strategy-data and recovery blockers open. Documentation checks are not implementation evidence.

---

## 15. Unresolved blockers and next action

### 15.1 Standing summary

| Gate | State | What is missing |
|---|---|---|
| G1 | **BLOCKED — PENDING APPROVAL** | Exact trust baseline and master specification are absent from supplied tree; owner decision and independent acceptance are not evidenced |
| G2 | **BLOCKED** | Terminal, demo login, authorised read-only diagnostic; without it §6.7 semantics stay `not proven` |
| G3 | **BLOCKED** | All product code; 85-114 engineering days, sequenced B-F |

### 15.2 Named unresolved risks, carried forward

1. Broker capabilities, symbol economics, commissions, swap and actual cost distributions are unverified; blockers B-2 through B-4 and B-13 remain open.
2. Reservation reconciliation, broker-date authority and drawdown evidence remain unauthenticated in v0.4.0; blockers B-5, B-6, B-17 and B-18 remain open.
3. Holdout history may be insufficient for a meaningful untouched sample; blockers B-10, B-12 and B-19 remain open.
4. OS-level writer permissions and target-host database topology are design-only and unproven; blockers B-14 and B-16 remain open.
5. No external backup destination or target filesystem durability proof exists; blockers B-11 and B-15 remain open.
5. The proposed empirical cost estimator does not guarantee future coverage. Tail events, gaps, dependence and regime shifts remain possible; unsupported or stale evidence refuses entry.
6. Actual loss can exceed planned risk under gaps or execution discontinuities. The 0.5% rule is a pre-trade risk-budget check, not an absolute market-loss guarantee.
7. Future architecture tests in `FUTURE_ARCHITECTURE_TEST_MATRIX.md` are all not executed. The current v0.4.0 test suite does not verify the proposed three-database architecture.
8. Linux RSS and independent security tooling remain unverified; blockers B-7 and B-8 remain open.

### 15.3 If the owner approves

**[DESIGN]** The next action is not code. It is to supply or replace the missing trust baseline and master specification, record a dated owner decision after independent review, and only then consider any separate diagnostic authorization. The current user boundary does not authorize broker access, implementation, or Phase 2.3. Other owner decisions for dependencies, backup, research thresholds, retention and validation remain open.

**Final principle, restated as a constraint on this design:** APEX learns continuously, researches autonomously, validates rigorously, and deploys only with human approval — and in this package "deploys" still means nothing more than "becomes eligible for shadow selection".

### 15.4 Revision history (prior revisions are historical)

| Revision | Date | Change |
|---|---|---|
| 1 | 2026-11-24 | First Stage A package: 12 artefacts, G1 mis-stated as CLOSED |
| 2 | 2026-11-24 | Independent-review corrections: G1 status corrected; verification boundary tightened to point of use; learning isolation, backup and audit authority defined; adapter semantics verification added; virtual fill realism defined; research bias controls and holdout discipline added; estimates and blockers updated |
| 3 | 2026-11-24 | Final technical clarifications: single-database isolation claim withdrawn in favour of three files; maximum lock-hold, decision latency, lock timeout, audit-failure and crash-recovery rules added; defensible cost bound replaces estimates, with refusal when unproven; sparse-tick path claims restricted to verified contiguous ticks with stop-first ambiguity flags; wireframe values labelled illustrative with a `NO VERIFIED DATA` first-run state; threats P-T10...P-T13, tests 35-42, estimates and blockers updated |
| 4.3 | 2026-11-25 | Complete documentation audit; corrected ETH 10× tick-value error; defined trust and broker-date requirements; added master findings, blocker, traceability, arithmetic and verification artifacts; design remains unimplemented; G1 BLOCKED |
| 4 | 2026-11-24 | Review of revision 3: cost components normalized to account currency through one four-stage pipeline with a fixed executable-price basis and no double-counted spread; contractual bounds separated from statistical allowances, with tolerance bounds, `RISK_ALLOWANCE_UNSUPPORTED` and immediate symbol suspension on a single breach; writer ownership enforced by OS lock, process identities and a canary, with the process diagram reconciled and research demoted to a submitter; the single-file fallback removed and the progress handler correctly described as a work budget rather than a wall-clock timer; three-file recovery defined as a fenced epoch with generation-mismatch refusal, deterministic replay and a projection digest; threats P-T14...P-T17, tests 43-48, estimates 85-114 and decisions D-19...D-22 added |
