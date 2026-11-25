#!/usr/bin/env python3
"""Source-only checks for unsafe shortcuts in the v0.1.1 package."""
import ast, json
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]
violations=[]
for path in sorted((HERE/"harness").glob("*.py")):
    source=path.read_text(encoding="utf-8")
    try: tree=ast.parse(source,filename=str(path))
    except SyntaxError as exc:
        violations.append({"file":str(path.relative_to(HERE)),"issue":f"syntax error: {exc}"}); continue
    for node in ast.walk(tree):
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
            for arg in node.args.args+node.args.kwonlyargs:
                if arg.arg.lower() in {"complete","completeness_valid","evidence_valid","is_valid","trusted","authenticated"}:
                    violations.append({"file":str(path.relative_to(HERE)),"issue":f"caller boolean shortcut parameter {arg.arg} in {node.name}"})
            for default in node.args.defaults+node.args.kw_defaults:
                if isinstance(default,ast.Constant) and isinstance(default.value,bool):
                    violations.append({"file":str(path.relative_to(HERE)),"issue":f"boolean default argument in {node.name}"})
        if isinstance(node,ast.Import):
            if any(a.name.split('.')[0] in {"socket","urllib","requests","httpx"} for a in node.names):
                violations.append({"file":str(path.relative_to(HERE)),"issue":"network-capable import"})
        if isinstance(node,ast.ImportFrom) and (node.module or "").split('.')[0] in {"socket","urllib","requests","httpx"}:
            violations.append({"file":str(path.relative_to(HERE)),"issue":"network-capable import"})
result={"status":"PASS" if not violations else "FAIL","checked_files":len(list((HERE/"harness").glob("*.py"))),"violations":violations}
print(json.dumps(result,indent=2))
raise SystemExit(0 if not violations else 1)
