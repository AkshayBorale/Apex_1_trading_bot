#!/usr/bin/env python3
"""AST-based offline-boundary audit for runtime, tests and verification tools."""
import ast
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN_IMPORTS = {
    "socket", "http", "urllib", "requests", "websocket", "MetaTrader5", "mt5",
    "httpx", "aiohttp", "smtplib", "ftplib", "telnetlib", "asyncio", "ssl", "importlib",
}
FORBIDDEN_CALLS = {
    "urlopen", "create_connection", "open_connection", "start_server",
    "OrderSend", "WebRequest", "send_order", "place_order",
}
FORBIDDEN_RECEIVERS = {
    "socket", "websocket", "requests", "urllib", "httpx", "aiohttp",
    "smtplib", "ftplib", "telnetlib",
}
SCAN_ROOTS = ("evidence_interface", "tests", "tools")
DYNAMIC_IMPORTS = {"__import__", "import_module"}
NETWORK_COMMANDS = {"curl", "wget", "nc", "netcat", "ncat", "ssh", "scp", "ftp"}


def _literal_string(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def audit():
    findings = []
    for root_name in SCAN_ROOTS:
        scan_root = ROOT / root_name
        if not scan_root.exists():
            continue
        for path in sorted(scan_root.rglob("*.py")):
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
                    if name in DYNAMIC_IMPORTS:
                        module = _literal_string(node.args[0]) if node.args else None
                        if module is None or module.split(".")[0] in FORBIDDEN_IMPORTS:
                            findings.append({"file": str(path.relative_to(ROOT)), "line": node.lineno, "finding": "DYNAMIC_IMPORT", "detail": module or "non-literal module"})
                    if name in FORBIDDEN_CALLS:
                        findings.append({"file": str(path.relative_to(ROOT)), "line": node.lineno, "finding": "FORBIDDEN_CALL", "detail": name})
                    if isinstance(node.func, ast.Attribute) and node.func.attr in {"connect", "open_connection"}:
                        receiver = node.func.value.id if isinstance(node.func.value, ast.Name) else ""
                        if receiver in FORBIDDEN_RECEIVERS or node.func.attr == "open_connection":
                            findings.append({"file": str(path.relative_to(ROOT)), "line": node.lineno, "finding": "FORBIDDEN_NETWORK_CONNECT", "detail": receiver + "." + node.func.attr})
                    # Catch shelling out to common network clients without banning
                    # the offline test harness's use of subprocess for pytest.
                    if name in {"run", "Popen", "call", "check_call", "check_output"} and isinstance(node.func, ast.Attribute):
                        command = node.args[0] if node.args else None
                        values = [part.value for part in ast.walk(command) if isinstance(part, ast.Constant) and isinstance(part.value, str)] if command else []
                        if any(value.split("/")[-1].lower() in NETWORK_COMMANDS for value in values):
                            findings.append({"file": str(path.relative_to(ROOT)), "line": node.lineno, "finding": "NETWORK_SUBPROCESS", "detail": values})
    return findings


if __name__ == "__main__":
    findings = audit()
    print("Evidence-interface offline boundary audit: %s (%d finding(s))" % ("FAIL" if findings else "PASS", len(findings)))
    for finding in findings:
        print(finding)
    sys.exit(bool(findings))
