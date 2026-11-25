#!/usr/bin/env python3
"""Static offline/safety audit scoped to v0.1.2 source."""
import ast,json
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]
violations=[]; files=sorted((HERE/"harness").glob("*.py"))
for path in files:
    try: tree=ast.parse(path.read_text(encoding="utf-8"),filename=str(path))
    except SyntaxError as exc: violations.append({"file":path.name,"issue":f"syntax:{exc}"}); continue
    for node in ast.walk(tree):
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
            for arg in node.args.args+node.args.kwonlyargs:
                if arg.arg.lower() in {"complete","validated","account_bound","evidence_valid","sequence_valid","trusted"}:
                    violations.append({"file":path.name,"issue":f"caller trust-assertion parameter {arg.arg}"})
        if isinstance(node,ast.Import):
            for alias in node.names:
                if alias.name.split('.')[0] in {"socket","urllib","requests","httpx","MetaTrader5"}:
                    violations.append({"file":path.name,"issue":f"network/broker import {alias.name}"})
        if isinstance(node,ast.ImportFrom) and (node.module or "").split('.')[0] in {"socket","urllib","requests","httpx","MetaTrader5"}:
            violations.append({"file":path.name,"issue":f"network/broker import {node.module}"})
result={"status":"PASS" if not violations else "FAIL","checked_files":len(files),"violations":violations,"synthetic_data_declaration":"SYNTHETIC TEST DATA — NOT BROKER EVIDENCE"}
print(json.dumps(result,indent=2)); raise SystemExit(0 if not violations else 1)
