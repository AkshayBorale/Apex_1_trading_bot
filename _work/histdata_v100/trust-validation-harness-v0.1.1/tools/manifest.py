from pathlib import Path
import hashlib
HERE=Path(__file__).resolve().parents[1]
ROOT=HERE.parent

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def build_manifest():
    inventory=(HERE/"BASELINE_INVENTORY.md").read_text(encoding="utf-8")
    paths=sorted(p for p in HERE.rglob("*") if p.is_file() and p.name not in {"CHANGE_MANIFEST.md","CHANGE_MANIFEST.sha256"})
    lines=["# Change Manifest — Trust Validation Harness v0.1.1","","Generated from file contents. This manifest and its detached checksum are excluded from self-hashing.","","## NEW v0.1.1 files","","| Path | SHA-256 |","|---|---|"]
    for path in paths: lines.append(f"| `{path.relative_to(ROOT).as_posix()}` | `{sha(path)}` |")
    lines += ["","## PROTECTED and historical comparisons","", "Protected application/design baselines and historical v0.1.0 files are listed with expected hashes in `BASELINE_INVENTORY.md`; isolation results record actual comparisons.",""]
    target=HERE/"reports"/"CHANGE_MANIFEST.md"; target.write_text("\n".join(lines),encoding="utf-8")
    (HERE/"CHANGE_MANIFEST.md").write_text("\n".join(lines),encoding="utf-8")
    checksum=sha(target)
    (HERE/"reports"/"CHANGE_MANIFEST.sha256").write_text(f"{checksum}  trust-validation-harness-v0.1.1/reports/CHANGE_MANIFEST.md\n",encoding="utf-8")
    return target
if __name__=="__main__": print(build_manifest())
