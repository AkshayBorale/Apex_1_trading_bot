# APEX-1M v0.4.0 Verification Report — Revision 4.2 Package

**Documentation revision:** APEX-PD-001 Revision 4.2  
**Code baseline:** v0.4.0 Offline Release Candidate, unchanged  
**Verification date:** 2026-11-25 (Asia/Calcutta)  
**Environment:** macOS 27.0.1 / Darwin kernel 27.0.0, arm64; Python 3.9.6; pytest 8.4.2; SQLite 3.54.0.  
**Scope:** Offline compile/static/test checks only. No broker or terminal access.

## Requested verification commands

| Command | Exit | Result | Duration / evidence |
|---|---:|---|---|
| `python3 -m compileall -q app tests tools` | 1 | The host Python cache location under `~/Library/Caches/com.apple.python/...` returned `PermissionError`; no source file was changed. | Initial attempt, ~0.1 s |
| `PYTHONPYCACHEPREFIX=/private/tmp/apex-rev42-pycache python3 -m compileall -q app tests tools` | 0 | All application, test, and tool Python files compiled successfully; cache directed to permitted temporary storage. | ~0.02 s |
| `python3 tools/static_audit.py` | 0 | `STATIC AUDIT: PASS (6 app modules parsed; offline boundary and migration call graph clean)` | <0.01 s |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -v --ignore=GPT_INDEPENDENT_REVIEW_PACKAGE` | 0 | 247 passed, 0 failed, 0 skipped. No code or tests modified. | 1.62 s; complete output in `TEST_OUTPUT.txt` |

The Python and pytest versions match the prior report. That report did not record kernel or SQLite versions, so exact OS/runtime equivalence cannot be established. This run is on macOS; it does not measure Linux RSS or target-VPS behavior.

## Results and limits

- Test baseline: 247 tests collected and executed unchanged. The tests exercise the existing v0.4.0 code, not the Revision 4.2 proposed three-database architecture.
- The initial exact compile command was blocked by the host's Python cache write location. The compile operation passed after directing bytecode output to `/private/tmp`.
- Linux RSS: **not measured**. macOS test `test_rss_memory_under_120mb` passed, but it does not close blocker B-7 or establish Linux memory use.
- External SAST/lint/type tools: **not executed**; no claim of completion. See blocker B-8.
- Broker metadata, XM/MT5 semantics, cost samples, target OS writer permissions, filesystem durability, backup/restore, and future architecture tests: **not executed**. See the authoritative blocker register and future test matrix.
- No dependencies were installed. No app, test, migration, config, risk-engine, or static-audit source was changed.

The previous v0.4.0 test report is retained as historical context at `../H_historical/TEST_REPORT_rev4.1.md`.
