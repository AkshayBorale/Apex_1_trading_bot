#!/usr/bin/env python3
"""Dependency-free static guard for the offline APEX runtime boundary."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"
FORBIDDEN_MODULES = {
    "MetaTrader5", "requests", "urllib", "socket", "subprocess", "httpx",
    "pandas", "sklearn", "numpy", "lightgbm",
}
FORBIDDEN_CALLS = {"eval", "exec", "OrderSend", "order_send", "WebRequest", "system"}
failures = []
files = sorted(APP.rglob("*.py"))
for path in files:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                if root in FORBIDDEN_MODULES:
                    failures.append(f"{path.relative_to(ROOT)}:{node.lineno}: forbidden import {root}")
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".", 1)[0]
            if root in FORBIDDEN_MODULES:
                failures.append(f"{path.relative_to(ROOT)}:{node.lineno}: forbidden import {root}")
        elif isinstance(node, ast.Call):
            name = node.func.id if isinstance(node.func, ast.Name) else (
                node.func.attr if isinstance(node.func, ast.Attribute) else "")
            if name in FORBIDDEN_CALLS:
                failures.append(f"{path.relative_to(ROOT)}:{node.lineno}: forbidden call {name}")

# Runtime schema DDL helpers may exist only as migration implementation details.
db_tree = ast.parse((APP / "db.py").read_text(encoding="utf-8"))
parents = {}
for node in ast.walk(db_tree):
    for child in ast.iter_child_nodes(node):
        parents[child] = node
for node in ast.walk(db_tree):
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {
        "_ensure_daily_columns", "_ensure_processed_deal_columns"
    }:
        owner = node
        while owner in parents and not isinstance(owner, (ast.FunctionDef, ast.AsyncFunctionDef)):
            owner = parents[owner]
        if getattr(owner, "name", None) != "_run_migrations":
            failures.append(f"app/db.py:{node.lineno}: schema helper called outside migration registry")

if failures:
    print("STATIC AUDIT: FAIL")
    print("\n".join(failures))
    raise SystemExit(1)
print(f"STATIC AUDIT: PASS ({len(files)} app modules parsed; offline boundary and migration call graph clean)")
