#!/usr/bin/env python3
"""Build standalone Stage 2 ZIP and test the extracted artifact offline."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "reports/APEX-1M-Stage2-Evidence-Interface-v1.0.0.zip"
MANIFEST = ROOT / "reports/FILE_MANIFEST.json"

subprocess.run([sys.executable, str(ROOT / "tools/build_manifest.py")], check=True)
with zipfile.ZipFile(str(ARCHIVE), "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
    for path in sorted(p for p in ROOT.rglob("*") if p.is_file() and p != ARCHIVE and "__pycache__" not in p.parts and p.suffix != ".pyc"):
        rel = path.relative_to(ROOT.parent).as_posix()
        zf.write(str(path), rel)

with zipfile.ZipFile(str(ARCHIVE)) as zf:
    bad = zf.testzip()
    if bad:
        raise SystemExit("ZIP CRC failure: " + bad)
    entries = set(zf.namelist())
    manifest_obj = json.loads(zf.read("evidence-interface-v1.0.0/reports/FILE_MANIFEST.json"))
    with tempfile.TemporaryDirectory(prefix="stage2-zip-smoke-", dir=str(ROOT / "reports")) as tmp:
        zf.extractall(tmp)
        extracted = Path(tmp) / "evidence-interface-v1.0.0"
        mismatches = []
        for row in manifest_obj["files"]:
            file_path = extracted / row["path"]
            actual = hashlib.sha256(file_path.read_bytes()).hexdigest() if file_path.is_file() else None
            if actual != row["sha256"]:
                mismatches.append(row["path"])
        if mismatches:
            raise SystemExit("Manifest mismatch after extraction: " + ", ".join(mismatches))
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        checks = [
            [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", str(extracted / "tests")],
            [sys.executable, str(extracted / "tools/static_audit.py")],
            [sys.executable, str(extracted / "tools/compile_check.py")],
        ]
        for cmd in checks:
            proc = subprocess.run(cmd, cwd=tmp, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            print("$ %s\n%s" % (" ".join(cmd), proc.stdout.rstrip()))
            if proc.returncode:
                raise SystemExit("Extracted package check failed: %d" % proc.returncode)

digest = hashlib.sha256(ARCHIVE.read_bytes()).hexdigest()
print("ZIP: %s" % ARCHIVE)
print("SHA-256: %s" % digest)
print("ZIP entries: %d; manifest files verified: %d; extracted tests/static/compile: PASS" % (len(entries), len(manifest_obj["files"])))
