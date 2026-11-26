# Independent verification

All commands below exited 0 in the final verification pass. Detailed JUnit-backed Stage 2 counts are in `reports/TEST_RESULTS.json`; mutation, baseline reproduction, and isolated v0.1.2 evidence are separate JSON reports.

| Gate | Actual result |
|---|---|
| v1.0.1 complete suite | 116 passed |
| Recovery / key registry | 25 / 25 passed |
| Volume | 4 passed |
| Broker date | 8 passed |
| Replay | 7 passed |
| Isolation | 1 passed |
| v1.0.0 disposable copy | 88 passed |
| Original v0.1.0 / v0.1.1 / v0.1.2 harnesses | 191 / 32 / 90 passed |
| Application tests | 247 passed |
| Static audit / compile | pass / 47 Python files compiled |
| Documentation / arithmetic audits | 12/12 pass / 3 fixtures pass |
| Protected hashes | 497/497 match |
| Targeted mutations | 13/13 detected |

v0.1.2 was run only from a temporary extraction of `APEX-1M-Trust-Validation-Harness-v0.1.2.zip`; the original report, manifest and archive hashes were unchanged. The current workspace had an already dirty parent project ZIP in Git status, but its recorded pre-v1.0.1 SHA-256 matched after all verification; v1.0.1 made no existing-file modification.
