#!/usr/bin/env python3
"""Build a deterministic SHA-256 manifest for package files, excluding self and ZIP."""
import hashlib
import json
from pathlib import Path
root = Path(__file__).resolve().parents[1]
manifest = root / "reports/FILE_MANIFEST.json"
archive = root / "reports/APEX-1M-Stage2-Evidence-Interface-v1.0.1.zip"
rows = []
for path in sorted(p for p in root.rglob("*") if p.is_file() and p not in (manifest, archive)):
    rows.append({"path": path.relative_to(root).as_posix(), "size_bytes": path.stat().st_size, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
manifest.write_text(json.dumps({"algorithm": "SHA-256", "file_count": len(rows), "files": rows}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print("Manifest covers %d files" % len(rows))
