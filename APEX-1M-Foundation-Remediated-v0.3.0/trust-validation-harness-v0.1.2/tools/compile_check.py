#!/usr/bin/env python3
"""Compile Python sources in memory without writing bytecode."""
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]
files=sorted(HERE.rglob("*.py")); errors=[]
for path in files:
    try: compile(path.read_text(encoding="utf-8"),str(path),"exec")
    except (SyntaxError,UnicodeDecodeError) as exc: errors.append({"path":str(path.relative_to(HERE)),"error":str(exc)})
print(f"COMPILE {'PASS' if not errors else 'FAIL'}: {len(files)} Python files, {len(errors)} errors")
for item in errors: print(item)
raise SystemExit(0 if not errors else 1)
