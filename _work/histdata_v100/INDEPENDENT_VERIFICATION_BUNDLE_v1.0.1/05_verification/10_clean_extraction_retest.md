# Clean-Extraction Retest — Release ZIP Taken From Inside This Bundle

This retest was performed on the release ZIP **as shipped inside this bundle**
(`01_release/APEX-1M-Historical-Data-Acquisition-v1.0.1.zip`), extracted to a
fresh temporary directory outside the working tree. It proves the evidence in
this bundle is self-contained: a reviewer who receives only this bundle can
reproduce the release's own results.

## Procedure

```bash
TMP=$(mktemp -d)
unzip -q 01_release/APEX-1M-Historical-Data-Acquisition-v1.0.1.zip -d "$TMP"
cd "$TMP/APEX-1M-Historical-Data-Acquisition-v1.0.1"
python3 -m pytest tests -q
python3 tools/static_audit.py
python3 -m compileall -q app tools tests
shasum -a 256 -c HISTDATA_PACKAGE_SHA256.txt
```

## Results (captured 2026-11-28)

| Check | Result |
|---|---|
| `pytest tests -q` | exit 0 — **851 passed in 3.65s** |
| `tools/static_audit.py` | exit 0 — `STATIC AUDIT: PASS (102 app modules parsed; offline boundary and migration call graph clean)` |
| `compileall app tools tests` | exit 0 — no output, no syntax errors |
| `shasum -c HISTDATA_PACKAGE_SHA256.txt` | exit 0 — **308/308 hashes OK** |
| Protected 13 files inside the extracted ZIP | **13/13 byte-identical** to baseline |
| Bundle's own `SHA256SUMS.txt` (checked in the same extraction) | **302/302 OK** |
| Release ZIP SHA-256 as shipped in this bundle | `663d7d9a29b25cd44685ca7ce8a0204d92953ceb07b507997ee47e0790b20449` |

Captured pytest tail:

```
...........................................................              [100%]
851 passed in 3.65s
```

Captured audit output:

```
STATIC AUDIT: PASS (102 app modules parsed; offline boundary and migration call graph clean)
```

## Interpretation

The release artifact in this bundle is functional and internally consistent on a
clean extraction, without the build working tree, without network access, and
without any data under `data/historical/`. The 851-test suite includes the
historical-data provider tests and the strategy safety-boundary tests that assert
the 13 protected hashes.

This is a reproduction of checks already recorded in `04_full_test_suite.txt` and
`05_static_audit.txt`; it is logged separately because it was run against the
bundled copy rather than the build tree. It does not transfer the reviewer's
decision to the authors — independent re-execution by the reviewer remains the
required step.
