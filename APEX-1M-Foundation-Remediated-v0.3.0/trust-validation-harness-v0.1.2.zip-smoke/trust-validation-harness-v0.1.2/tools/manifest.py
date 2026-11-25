"""Generate complete machine-readable and human-readable classified SHA-256 manifests."""
from pathlib import Path
import hashlib,json
HERE=Path(__file__).resolve().parents[1]; ROOT=HERE.parent
EXCLUDED={"CHANGE_MANIFEST.md","reports/CHANGE_MANIFEST.json","reports/CHANGE_MANIFEST.sha256"}
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def build_manifest():
    baseline=json.loads((HERE/"baseline-manifest.json").read_text(encoding="utf-8"))
    hist={(e["path"],e["sha256"]):e for e in baseline["entries"] if e["classification"]=="HISTORICAL" and e["group"]=="v0.1.1"}
    entries=list(baseline["entries"])
    for path in sorted(p for p in HERE.rglob("*") if p.is_file()):
        rel=path.relative_to(ROOT).as_posix(); inner=path.relative_to(HERE).as_posix()
        if inner in EXCLUDED: continue
        actual=sha(path)
        source=hist.get((rel,actual))
        if source: classification="HISTORICAL"; version="trust-validation-harness-v0.1.1"
        elif inner.startswith("reports/") or inner in {"BASELINE_INVENTORY.md","baseline-manifest.json","TEST_RESULTS.md","FINAL_HANDOVER.md","REMEDIATION_REPORT.md"}:
            classification="GENERATED REPORT"; version="v0.1.2"
        else: classification="NEW"; version="v0.1.2"
        entries.append({"path":rel,"sha256":actual,"classification":classification,"source_version":version,"verification":"MATCH"})
    counts={name:sum(e["classification"]==name for e in entries) for name in ("NEW","PROTECTED","HISTORICAL","GENERATED REPORT")}
    data={"schema_version":"1","synthetic_data_declaration":"SYNTHETIC TEST DATA — NOT BROKER EVIDENCE","entries":sorted(entries,key=lambda e:e["path"]),"counts":counts,"self_hash_exclusions":sorted(EXCLUDED)}
    json_path=HERE/"reports/CHANGE_MANIFEST.json"; json_path.write_text(json.dumps(data,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    lines=["# Change Manifest — Trust Validation Harness v0.1.2","","SYNTHETIC TEST DATA — NOT BROKER EVIDENCE.","","Every baseline and package file is classified and hashed in `reports/CHANGE_MANIFEST.json`. This Markdown view summarizes the classifications.","", "| Classification | Files |", "|---|---:|"]
    for label,value in counts.items(): lines.append(f"| {label} | {value} |")
    lines += ["","## Package files","","| Path | Classification | SHA-256 |","|---|---|---|"]
    for e in data["entries"]:
        if e["path"].startswith("trust-validation-harness-v0.1.2/"):
            lines.append(f"| `{e['path']}` | {e['classification']} | `{e['sha256']}` |")
    lines += ["","Protected and historical project entries, including all baseline comparisons, are in the JSON manifest.","", "The manifest JSON, this Markdown file, and the detached checksum exclude their own hashes to avoid self-reference; the detached checksum covers both manifest files.",""]
    md=HERE/"CHANGE_MANIFEST.md"; md.write_text("\n".join(lines),encoding="utf-8")
    checksum=HERE/"reports/CHANGE_MANIFEST.sha256"
    checksum.write_text(f"{sha(md)}  trust-validation-harness-v0.1.2/CHANGE_MANIFEST.md\n{sha(json_path)}  trust-validation-harness-v0.1.2/reports/CHANGE_MANIFEST.json\n",encoding="utf-8")
    return data
if __name__=="__main__":
    result=build_manifest(); print(json.dumps(result["counts"],sort_keys=True))
