#!/usr/bin/env python3
"""Compile source in memory without creating bytecode files."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
files = sorted(ROOT.rglob("*.py"))
errors = []
for path in files:
    try:
        source = path.read_bytes().decode("utf-8")
        compile(source, str(path), "exec")
    except (OSError, UnicodeError, SyntaxError) as exc:
        errors.append((path.relative_to(ROOT).as_posix(), type(exc).__name__, str(exc)))
print("Compiled %d Python files; %d error(s)" % (len(files), len(errors)))
for error in errors:
    print(error)
sys.exit(bool(errors))
