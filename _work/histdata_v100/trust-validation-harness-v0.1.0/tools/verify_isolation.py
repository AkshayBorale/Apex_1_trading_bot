#!/usr/bin/env python3
"""Static isolation check and SHA-256 manifest generator; limited assurance only."""
import ast, hashlib, re, subprocess, sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
HARNESS=Path(__file__).resolve().parents[1]
INVENTORY=HARNESS/"BASELINE_INVENTORY.md"
FORBIDDEN_IMPORTS={"MetaTrader5","mt5linux","requests","urllib","httpx","socket","http","ftplib","websocket","paramiko"}
FORBIDDEN_CALLS={"OrderSend","order_send","WebRequest","urlopen","connect","send_order","modify_order","cancel_order","close_position"}

def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def inventory_hashes():
    result={}
    for line in INVENTORY.read_text(encoding="utf-8").splitlines():
        m=re.match(r"\| `(.+)` \| `([0-9a-f]{64})` \|$",line)
        if m: result[m.group(1)]=m.group(2)
    return result

def main():
    baseline=inventory_hashes(); failures=[]; protected=[]
    for rel,expected in baseline.items():
        path=ROOT/rel
        actual=sha(path) if path.is_file() else "MISSING"
        protected.append({"path":rel,"sha256":actual,"classification":"PROTECTED","baseline_comparison":"MATCH" if actual==expected else "MISMATCH"})
        if actual!=expected: failures.append(f"protected file changed or missing: {rel}")
    status=subprocess.run(["git","status","--short","--untracked-files=all"],cwd=ROOT,text=True,capture_output=True,check=True).stdout.splitlines()
    for line in status:
        rel=line[3:].strip()
        if not rel.startswith("trust-validation-harness-v0.1.0/"):
            failures.append(f"change outside isolated harness: {rel}")
    new_files=[]
    for path in sorted(HARNESS.rglob("*")):
        if not path.is_file() or path.name in {"CHANGE_MANIFEST.md","CHANGE_MANIFEST.sha256","isolation-results.json"}: continue
        rel=path.relative_to(ROOT).as_posix()
        new_files.append({"path":rel,"sha256":sha(path),"classification":"NEW","baseline_comparison":"NOT_APPLICABLE"})
        if path.suffix==".py":
            try: tree=ast.parse(path.read_text(encoding="utf-8"),filename=rel)
            except SyntaxError as e: failures.append(f"syntax error in {rel}:{e.lineno}"); continue
            for node in ast.walk(tree):
                if isinstance(node,ast.Import):
                    for alias in node.names:
                        if alias.name.split(".")[0] in FORBIDDEN_IMPORTS: failures.append(f"forbidden import {alias.name} in {rel}")
                elif isinstance(node,ast.ImportFrom):
                    if (node.module or "").split(".")[0] in FORBIDDEN_IMPORTS: failures.append(f"forbidden import {node.module} in {rel}")
                elif isinstance(node,ast.Call):
                    name=node.func.id if isinstance(node.func,ast.Name) else (node.func.attr if isinstance(node.func,ast.Attribute) else "")
                    if name in FORBIDDEN_CALLS: failures.append(f"forbidden execution/network call {name} in {rel}")
    result="PASS" if not failures else "FAIL"
    report={"synthetic_data_declaration":"SYNTHETIC TEST DATA — NOT BROKER EVIDENCE","result":result,"scope":"Static isolation check; not a complete security audit.","checks":{"protected_hashes":"PASS" if not any("protected file" in f for f in failures) else "FAIL","changes_confined_to_harness":"PASS" if not any("outside isolated" in f for f in failures) else "FAIL","python_ast_network_and_execution_scan":"PASS" if not any("forbidden" in f for f in failures) else "FAIL"},"failures":failures,"protected_files":protected,"new_files":new_files}
    import json
    isolation_path=HARNESS/"reports"/"isolation-results.json"
    isolation_path.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    new_files.append({"path":isolation_path.relative_to(ROOT).as_posix(),"sha256":sha(isolation_path),"classification":"NEW","baseline_comparison":"NOT_APPLICABLE"})
    manifest=HARNESS/"CHANGE_MANIFEST.md"
    lines=["# Change Manifest — Trust Validation Harness v0.1.0","","SHA-256 values are computed from repository files. Protected hashes compare against the Phase 0 inventory. The manifest excludes itself and its detached checksum because those hashes would be self-referential. The isolation report is included in the manifest.","","Isolation result: **"+result+"**","","## New files","","| Path | SHA-256 | Class | Baseline comparison |","|---|---|---|---|"]
    lines += [f"| `{x['path']}` | `{x['sha256']}` | NEW | NOT_APPLICABLE |" for x in new_files]
    lines += ["","## Protected files","","| Path | SHA-256 | Class | Baseline comparison |","|---|---|---|---|"]
    lines += [f"| `{x['path']}` | `{x['sha256']}` | PROTECTED | {x['baseline_comparison']} |" for x in protected]
    manifest.write_text("\n".join(lines)+"\n",encoding="utf-8")
    mhash=sha(manifest); (HARNESS/"reports"/"CHANGE_MANIFEST.sha256").write_text(f"{mhash}  trust-validation-harness-v0.1.0/CHANGE_MANIFEST.md\n",encoding="utf-8")
    print(f"ISOLATION: {result}; {len(protected)} protected files compared; {len(new_files)} new files scanned; {len(failures)} findings")
    if failures:
        print("\n".join(failures)); return 1
    return 0

if __name__=="__main__": raise SystemExit(main())
