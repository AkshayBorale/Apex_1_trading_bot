# APEX-1M v0.4.0 Verification Report — Revision 4.3

**Documentation revision:** APEX-PD-001 Revision 4.3  
**Code baseline:** v0.4.0 Offline Release Candidate, unchanged  
**Verification date:** 2026-11-25 (Asia/Kolkata)  
**Environment:** macOS / arm64; Python 3.9.6; pytest 8.4.2.  
**Scope:** Offline compile, static boundary audit, and existing test suite only. No broker, terminal, or trading access.

## Commands and results

| Command | Exit | Result | Retained evidence |
|---|---:|---|---|
| `PYTHONPYCACHEPREFIX=/private/tmp/apex-rev43-pycache python3 -m compileall -q app tests tools` | 0 | All app, test, and tool Python files compiled. | `COMPILE_OUTPUT.txt` |
| `python3 tools/static_audit.py` | 0 | 6 app modules parsed; offline boundary and migration call graph clean. | `STATIC_AUDIT_OUTPUT.txt` |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -v --ignore=GPT_INDEPENDENT_REVIEW_PACKAGE` | 0 | 247 passed, 0 failed, 0 skipped. | `TEST_OUTPUT.txt` |
| `python3 tools/documentation_arithmetic_audit.py` | 0 | Three Decimal fixture checks passed; price-risk paths agree; conservative cent ceilings verified. | `DOCUMENTATION_ARITHMETIC_OUTPUT.txt` |

## Limits

The 247 tests exercise the existing v0.4.0 code, not the proposed Revision 4.3 architecture. The prior 64-case architecture matrix and 33-case addendum remain `[REQUIRED — NOT EXECUTED]`. Linux RSS, external SAST/lint/type review, broker metadata and semantics, target-host writer ACLs, filesystem durability, backup/restore, and PDF layout were not verified. No Revision 4.3 PDF was generated because the required PDF tooling was unavailable.

No application source, application test, `tools/static_audit.py`, or existing v0.4.0 release ZIP was changed; byte-level baseline hashes are retained in the handover verification record. No dependencies were installed. No broker, network, order-routing, or terminal action occurred. G1 remains **BLOCKED**; Phase 2.3 remains **NOT AUTHORIZED**.
