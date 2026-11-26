#!/usr/bin/env python3
"""Offline AST-only import and call audit for Stage 2 source."""
import ast
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN_IMPORTS = {"socket", "http", "urllib", "requests", "websocket", "MetaTrader5", "mt5"}
FORBIDDEN_CALLS = {"urlopen", "create_connection", "OrderSend", "WebRequest", "send_order", "place_order"}
FORBIDDEN_RECEIVERS = {"socket", "websocket", "requests", "urllib"}


def audit():
    findings = []
    for path in sorted((ROOT / "evidence_interface").rglob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (OSError, UnicodeError, SyntaxError) as exc:
            findings.append({"file": str(path.relative_to(ROOT)), "finding": "PARSE_ERROR", "detail": type(exc).__name__})
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] in FORBIDDEN_IMPORTS:
                        findings.append({"file": str(path.relative_to(ROOT)), "line": node.lineno, "finding": "FORBIDDEN_IMPORT", "detail": alias.name})
            elif isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] in FORBIDDEN_IMPORTS:
                findings.append({"file": str(path.relative_to(ROOT)), "line": node.lineno, "finding": "FORBIDDEN_IMPORT", "detail": node.module})
            elif isinstance(node, ast.Call):
                name = node.func.id if isinstance(node.func, ast.Name) else (node.func.attr if isinstance(node.func, ast.Attribute) else "")
                if name in FORBIDDEN_CALLS:
                    findings.append({"file": str(path.relative_to(ROOT)), "line": node.lineno, "finding": "FORBIDDEN_CALL", "detail": name})
                if isinstance(node.func, ast.Attribute) and node.func.attr == "connect" and isinstance(node.func.value, ast.Name) and node.func.value.id in FORBIDDEN_RECEIVERS:
                    findings.append({"file": str(path.relative_to(ROOT)), "line": node.lineno, "finding": "FORBIDDEN_NETWORK_CONNECT", "detail": node.func.value.id + ".connect"})
    return findings


if __name__ == "__main__":
    findings = audit()
    print("Stage 2 AST static audit: %s (%d finding(s))" % ("FAIL" if findings else "PASS", len(findings)))
    for finding in findings:
        print(finding)
    sys.exit(bool(findings))
