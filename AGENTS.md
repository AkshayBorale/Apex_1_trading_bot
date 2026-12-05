# AGENTS.md — APEX-1M Repository Rules

## Mission
Develop APEX-1M against `SPEC.md` and `TODO.md`. Use `AUTONOMOUS_EXECUTION.md` for continuous work. Optimize for net expectancy after realistic costs, risk-adjusted returns, execution quality, reliability, and reproducible evidence—not trade frequency.

## Preflight before any edit
1. Inspect `pwd`, `git status --short --branch`, branch, HEAD, remotes, recent commits.
2. Confirm repository and application package.
3. Read `README_FIRST.md`, `SPEC.md`, `TODO.md`, `AUTONOMOUS_EXECUTION.md`, `AUTONOMOUS_CHECKPOINT.md`, `PROGRESS.md` if present, current blocker register, and task-specific design.
4. Inspect relevant source, callers, tests, and reports.
5. Identify and preserve all unrelated modified/untracked files.
6. Verify the approved `hermes-dev` branch and its base. If missing or unexpected, stop; do not guess/reset/create/rebase.

## Git policy
- Autonomous implementation only on owner-approved `hermes-dev`.
- Push completed, validated task commits to `hermes-dev` is authorized by the owner’s handoff policy.
- Never work directly on main/master/release/Phase 0 candidate unless explicitly instructed.
- Never reset, clean, stash, overwrite, discard, or force-push.
- Do not merge PRs, publish releases, deploy, or change branch protections without explicit owner authorization.
- Stage only task-owned files; inspect staged/unstaged diffs before commit.
- After push, verify remote branch SHA and CI run against that exact SHA.

## Safety boundary
Current mode: **OFFLINE / SHADOW_SIM ONLY**.

Never connect to XM/MT5/broker/account; implement or invoke `OrderSend`, broker-facing `WebRequest`, or order routing; start Demo/live execution; modify VPS/SSH/Wine/systemd/firewall/Chrony/OS/remote services; touch baseline EA `Magic=1001`, `gold-agent.service` port 8000, `mt5-wine.service`, or unrelated services; access or modify `.env`, credentials, tokens, private keys, HMAC keys, or secret files. No hidden network access or telemetry. A test/report/merge never authorizes trading.

## Product invariants — do not weaken
- 0.5% equity risk per trade.
- Minimum net R:R 1:2.
- Daily drawdown lock 2%.
- Maximum one concurrent position.
- Maximum five daily entries.
- Three consecutive losses => 30-minute cooldown.
- Spread/SL ratio <=20%.
- Mandatory SL and TP.
- No martingale, grid, or averaging down.
- Fail closed when symbol economics, FX conversion, data integrity, or risk inputs are invalid/unavailable.
- Preserve all agreed instruments and strategy families. No silent scope cuts.

If source conflicts with an invariant, reproduce and report; do not silently reinterpret.

## Engineering loop
For one task at a time:
1. Confirm acceptance criteria/dependencies.
2. Inspect implementation and tests.
3. Add/update focused tests first where practical.
4. Implement smallest safe complete change.
5. Run focused tests, then full suite when feasible.
6. Run compile/static/security/mutation checks relevant to the change.
7. Review full diff for scope, safety, determinism, and accidental edits.
8. Update evidence/docs, `TODO.md`, `PROGRESS.md`, and `AUTONOMOUS_CHECKPOINT.md`.
9. Commit and push to `hermes-dev` after validation.
10. Verify remote SHA and exact-head CI.
11. Continue to next eligible task.

Recorded validation commands (verify paths/workflow first):
```bash
python -m pytest -v
python -m compileall -q app tests tools
python tools/static_audit.py
python tools/f3_r4_mutation_gate.py
```
Python 3.12 was used by recorded CI. Run from the appropriate application package directory. Do not invent a startup command or start services.

## Data/security rules
Use offline deterministic fixtures. Label synthetic data. Local HMAC is not proof of broker authenticity. Verify actual DB topology/migrations; do not assume the design-only three-DB layout exists. Never expose secrets in logs/tests/reports/commits. Never weaken audits/mutation tests merely to obtain green CI. Do not delete/skip/xfail a failing security test without sound documented rationale and owner approval where material.

## Evidence
Distinguish implemented, partial, design-only, blocked, and unauthorized. Completion claims must cite code/tests/reports and exact SHA. Historical test counts are not current evidence. Do not close blockers by editing a register. Preserve untracked evidence docs. Never fabricate review approvals.

## Stop conditions
Stop the affected task for missing authorization, unexpected branch/worktree, need for prohibited external access, risk weakening, missing authoritative evidence, unresolved security/integrity failure, conflicting requirements, or any merge/deploy/broker/trading action. Independent review and owner acceptance must remain independent. If other safe independent tasks exist, record the blocker and continue only with those.

## Completion report
Record task ID, criteria, branch/base/final SHA, changed files, exact commands/results, audits, evidence updates, risks/limitations, remaining blockers, and next eligible task.
