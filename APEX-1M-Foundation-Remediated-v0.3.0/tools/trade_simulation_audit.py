#!/usr/bin/env python3
"""Offline-boundary audit for the Trade Simulation Engine.

Scans simulation source only; it never imports or executes it.  Reports
forbidden broker/network/order modules, calls, tokens and system-clock reads.
"""
from __future__ import annotations

import argparse
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TARGET = ROOT / "app" / "simulation"
FORBIDDEN_MODULES = {
    "MetaTrader5", "mt5", "requests", "urllib", "socket", "http", "httpx",
    "subprocess", "asyncio", "paramiko", "os", "sys",
}
FORBIDDEN_CALLS = {
    "eval", "exec", "OrderSend", "order_send", "WebRequest", "system",
    "Popen", "run", "connect", "create_connection",
}
FORBIDDEN_TOKENS = (
    "MetaTrader5", "OrderSend", "order_send", "WebRequest", "XM_Agent_Bridge",
    "magic=1001", "import mt5", "systemctl", "paramiko",
)
CLOCK_PATTERN = re.compile(r"datetime\.(now|utcnow)\(|time\.time\(")


def audit(root: Path) -> list[str]:
    target = Path(root)
    files = sorted(target.rglob("*.py"))
    problems: list[str] = []
    for path in files:
        text = path.read_text(encoding="utf-8")
        relative = path.relative_to(target)
        try:
            tree = ast.parse(text, filename=str(path))
        except SyntaxError as exc:
            problems.append(f"{relative}: SYNTAX_ERROR: {exc}")
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root_name = alias.name.split(".", 1)[0]
                    if root_name in FORBIDDEN_MODULES:
                        problems.append(f"{relative}:{node.lineno}: FORBIDDEN_IMPORT {root_name}")
            elif isinstance(node, ast.ImportFrom):
                root_name = (node.module or "").split(".", 1)[0]
                if root_name in FORBIDDEN_MODULES:
                    problems.append(f"{relative}:{node.lineno}: FORBIDDEN_IMPORT {root_name}")
            elif isinstance(node, ast.Call):
                name = node.func.id if isinstance(node.func, ast.Name) else (
                    node.func.attr if isinstance(node.func, ast.Attribute) else "")
                if name in FORBIDDEN_CALLS:
                    problems.append(f"{relative}:{node.lineno}: FORBIDDEN_CALL {name}")
        for token in FORBIDDEN_TOKENS:
            if token in text:
                problems.append(f"{relative}: FORBIDDEN_TOKEN {token}")
        if CLOCK_PATTERN.search(text):
            problems.append(f"{relative}: SYSTEM_CLOCK_READ")
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=str(DEFAULT_TARGET))
    args = parser.parse_args(argv)
    target = Path(args.root)
    if not target.exists():
        print(f"TRADE SIMULATION OFFLINE AUDIT: FAIL (missing {target})")
        return 1
    problems = audit(target)
    if problems:
        print("TRADE SIMULATION OFFLINE AUDIT: FAIL")
        print("\n".join(problems))
        return 1
    count = len(list(target.rglob("*.py")))
    print(f"TRADE SIMULATION OFFLINE AUDIT: PASS ({count} modules; no broker/network/execution/clock)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
