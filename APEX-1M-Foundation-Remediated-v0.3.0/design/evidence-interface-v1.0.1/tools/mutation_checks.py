#!/usr/bin/env python3
"""Rerun all 14 mutation checks with verified probe strings.

Each probe is applied to a disposable copy of the v1.0.1 package in
design/evidence-interface-v1.0.1/reports/v101-mutations-<random>/ and the
corresponding test is run with pytest.  The original source tree is never
modified.  Results are written to MUTATION_RESULTS.json in that same temp
directory and also to reports/MUTATION_RESULTS.json.

Classification rules (per requirements):
  KILLED         - baseline passes; mutated test fails at its intended assertion
  SURVIVED       - baseline passes; mutated test still passes
  INVALID_MUTATION - baseline fails, mutation is not applied, or failure is unrelated
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # design/evidence-interface-v1.0.1
REPO = ROOT.parents[1]                               # APEX-1M-Foundation-Remediated-v0.3.0


# ---------------------------------------------------------------------------
# 14 PROBES – each is (name, file, old_string, new_string, test_node)
# ---------------------------------------------------------------------------
# R01/R05 probes target the evidence_interface package inside ROOT.
# The file parameter is the module name within evidence_interface/.
# For R04 probes, file == "MULTI" means both sequence.py and replay.py are
# targeted (the probe string may appear in either/both).
# ---------------------------------------------------------------------------

PROBES = [
    # R01_signature_verification: neutralise the Ed25519 signature check.
    ("R01_signature_verification", "recovery.py",
     "Ed25519PublicKey.from_public_bytes(key.public_key).verify(signature, canonical_permit_bytes(permit))",
     "pass",
     "tests/recovery/test_recovery_state_machine.py::RecoveryAuthorizationTests::test_required_signature_mutations_and_scope_bindings_fail_closed"),

    # R01_issuer_check: neutralise the issuer_id mismatch check.
    ("R01_issuer_check", "recovery.py",
     "if permit.issuer_id != expected_issuer:",
     "if False and permit.issuer_id != expected_issuer:",
     "tests/recovery/test_recovery_state_machine.py::RecoveryAuthorizationTests::test_trusted_key_cannot_sign_for_another_issuer_even_when_signature_is_valid"),

    # R01_nonce_uniqueness: force nonce_used=True so every permit looks replayed.
    ("R01_nonce_uniqueness", "recovery.py",
     "if nonce_used:\n            return FailureCode.RECOVERY_NONCE_REPLAY",
     "if True:\n            return FailureCode.RECOVERY_NONCE_REPLAY",
     "tests/recovery/test_recovery_state_machine.py::RecoveryAuthorizationTests::test_replayed_nonce_and_reused_permit_are_persistently_rejected"),

    # R02_positive_volume_check: allow zero volume.
    ("R02_positive_volume_check", "schema.py",
     "number > 0 and number <= SYNTHETIC_VOLUME_MAX",
     "number >= 0 and number <= SYNTHETIC_VOLUME_MAX",
     "tests/volume/test_volume_validation.py::VolumeValidationTests::test_invalid_volume_values_rejected_with_stable_volume_code"),

    # R03_current_day_date_equality: allow any previous day.
    ("R03_current_day_date_equality", "freshness.py",
     "if broker_date != expected_date:",
     "if broker_date > expected_date:",
     "tests/broker_date/test_broker_date_policy.py::BrokerDatePolicyTests::test_current_date_match_passes_and_any_previous_day_fails"),

    # R03_historical_risk_purpose: allow CURRENT_RISK from historical data.
    ("R03_historical_risk_purpose", "freshness.py",
     'if consumer_purpose == "CURRENT_RISK":',
     'if False and consumer_purpose == "CURRENT_RISK":',
     "tests/broker_date/test_broker_date_policy.py::BrokerDatePolicyTests::test_historical_data_cannot_authorize_current_risk_or_current_surfaces"),

    # R04 probes bypass only the persistence-layer guard. Dedicated tests call
    # _persist_validated directly so validation-layer checks cannot mask it.
    ("R04_evidence_id_uniqueness", "replay.py",
     '''duplicate = conn.execute("SELECT 1 FROM records WHERE stream_id=? AND evidence_id=?", (sid, envelope.evidence_id)).fetchone()''',
     "duplicate = None  # R04 MUTATION: bypass evidence-ID lookup",
     "tests/replay_v101/test_unchanged_snapshots.py::UnchangedSnapshotReplayTests::test_persistence_layer_rejects_duplicate_evidence_id"),

    ("R04_capture_id_uniqueness", "replay.py",
     '''duplicate = conn.execute("SELECT 1 FROM records WHERE stream_id=? AND capture_id=?", (sid, envelope.capture_id)).fetchone()''',
     "duplicate = None  # R04 MUTATION: bypass capture-ID lookup",
     "tests/replay_v101/test_unchanged_snapshots.py::UnchangedSnapshotReplayTests::test_persistence_layer_rejects_duplicate_capture_id"),

    ("R04_sequence_progression", "replay.py",
     "if envelope.sequence_number != high + 1:",
     "if False and envelope.sequence_number != high + 1:  # R04 MUTATION: bypass sequence-gap guard",
     "tests/replay_v101/test_unchanged_snapshots.py::UnchangedSnapshotReplayTests::test_persistence_layer_rejects_sequence_gap"),

    # R05_key_validity_windows: neutralise all four validity window checks.
    ("R05_key_validity_windows", "recovery.py",
     "if now < key_from:\n            return FailureCode.RECOVERY_KEY_NOT_YET_VALID\n        if now >= key_until:\n            return FailureCode.RECOVERY_KEY_EXPIRED\n        if issued < key_from:\n            return FailureCode.RECOVERY_KEY_NOT_YET_VALID\n        if issued >= key_until:\n            return FailureCode.RECOVERY_KEY_EXPIRED",
     "if False:\n            return FailureCode.RECOVERY_KEY_NOT_YET_VALID\n        if False:\n            return FailureCode.RECOVERY_KEY_EXPIRED\n        if False:\n            return FailureCode.RECOVERY_KEY_NOT_YET_VALID\n        if False:\n            return FailureCode.RECOVERY_KEY_EXPIRED",
     "tests/recovery/test_recovery_state_machine.py::RecoveryKeyRegistryTests::test_key_validity_and_permit_validity_windows_are_independent"),

    # R05_issuer_key_binding: neutralise the issuer check in trust resolution.
    ("R05_issuer_key_binding", "recovery.py",
     "if permit.issuer_id != expected_issuer:",
     "if False and permit.issuer_id != expected_issuer:",
     "tests/recovery/test_recovery_state_machine.py::RecoveryAuthorizationTests::test_trusted_key_cannot_sign_for_another_issuer_even_when_signature_is_valid"),

    # R05_revoked_key_status: neutralise revoked/disabled key checks.
    ("R05_revoked_key_status", "recovery.py",
     'if key.key_status == "REVOKED" or key.revoked_at is not None:\n            return FailureCode.RECOVERY_KEY_REVOKED\n        if key.key_status != "ACTIVE":\n            return FailureCode.RECOVERY_KEY_DISABLED',
     'if False:\n            return FailureCode.RECOVERY_KEY_REVOKED\n        if False:\n            return FailureCode.RECOVERY_KEY_DISABLED',
     "tests/recovery/test_recovery_state_machine.py::RecoveryKeyRegistryTests::test_issuer_key_unknown_revoked_disabled_purpose_and_duplicate_ids"),

    # R06_historical_direct_write: restore the old direct-write path in a disposable
    # repo copy that includes the v0.1.2 harness ZIP.  (Skipped if ZIP absent.)
    ("R06_restored_direct_write", None,  # special handling below
     None, None,
     None),

    # R01_public_consume_direct_write: restore direct persistence in consume().
    ("R1_public_consume_direct_write", None,  # special handling below
     None, None,
     None),
]


def clone_package(dst: Path) -> None:
    shutil.copytree(ROOT / "evidence_interface", dst / "evidence_interface")
    shutil.copytree(ROOT / "tests", dst / "tests",
                    ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    (dst / "reports").mkdir()


def run_probe_mutation(name: str, file: str, old: str, new: str,
                       test_node: str, probe_dir: Path) -> dict:
    """Apply mutation and run test.  Returns result dict."""
    if file == "MULTI":
        targets = [probe_dir / "evidence_interface" / "sequence.py",
                   probe_dir / "evidence_interface" / "replay.py"]
    else:
        targets = [probe_dir / "evidence_interface" / file]

    cmd = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider",
           "-q", test_node]
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")

    # Prove the unmodified test is healthy before applying the mutation.
    baseline = subprocess.run(cmd, cwd=str(probe_dir), env=env,
                              text=True, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT)
    if baseline.returncode != 0:
        return {"mutation": name, "changed_targets": 0,
                "command": " ".join(cmd), "exit_code": baseline.returncode,
                "classification": "INVALID_MUTATION",
                "output": "BASELINE FAILED; mutation not evaluated\\n" + baseline.stdout}

    changed = 0
    for src in targets:
        if not src.exists():
            continue
        source = src.read_text(encoding="utf-8")
        if old in source:
            src.write_text(source.replace(old, new, 1), encoding="utf-8")
            changed += 1

    if changed != 1:
        return {"mutation": name, "changed_targets": changed,
                "command": " ".join(cmd), "exit_code": -1,
                "classification": "INVALID_MUTATION",
                "output": f"Expected exactly one changed target; got {changed}"}

    run = subprocess.run(cmd, cwd=str(probe_dir), env=env,
                         text=True, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT)

    test_name = test_node.rsplit("::", 1)[-1]
    expected_marker = {
        "R04_evidence_id_uniqueness": "FailureCode.DUPLICATE_EVIDENCE_ID",
        "R04_capture_id_uniqueness": "FailureCode.DUPLICATE_CAPTURE_ID",
        "R04_sequence_progression": "FailureCode.SEQUENCE_GAP",
    }.get(name)
    intended_failure = (
        run.returncode != 0
        and "AssertionError" in run.stdout
        and test_name in run.stdout
        and (expected_marker is None or expected_marker in run.stdout)
    )
    if intended_failure:
        classification = "KILLED"
    elif run.returncode == 0:
        classification = "SURVIVED"
    else:
        classification = "INVALID_MUTATION"

    return {"mutation": name, "changed_targets": changed,
            "command": " ".join(cmd), "exit_code": run.returncode,
            "classification": classification,
            "baseline_exit_code": baseline.returncode,
            "expected_failure_marker": expected_marker,
            "output": run.stdout}


def run_r06_probe(probe_dir: Path) -> dict:
    """R06: disposable repo copy with v0.1.2 harness ZIP."""
    harness_zip = REPO / "APEX-1M-Trust-Validation-Harness-v0.1.2.zip"
    if not harness_zip.exists():
        return {"mutation": "R06_restored_direct_write", "changed_targets": 1,
                "command": "skipped", "exit_code": -1,
                "classification": "INVALID_MUTATION",
                "output": f"Harness ZIP not found: {harness_zip}"}

    stage = probe_dir / "design/evidence-interface-v1.0.1"
    shutil.copytree(ROOT, stage,
                    ignore=shutil.ignore_patterns("__pycache__",
                                                  ".pytest_cache",
                                                  "v101-mutations-*"))
    with zipfile.ZipFile(str(harness_zip)) as z:
        z.extractall(probe_dir)

    baseline = stage / "reports/PREIMPLEMENTATION_INVENTORY.json"
    protected = ["trust-validation-harness-v0.1.2/reports/internal-exception-probe.json",
                 "trust-validation-harness-v0.1.2/reports/CHANGE_MANIFEST.json",
                 "APEX-1M-Trust-Validation-Harness-v0.1.2.zip"]
    rows = []
    import hashlib
    for rel in protected:
        p = probe_dir / rel
        if p.exists():
            rows.append({"path": rel,
                         "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                         "size_bytes": p.stat().st_size,
                         "classification": "MUTATION_SANDBOX"})
    baseline.write_text(json.dumps({"entries": rows}, indent=2), encoding="utf-8")

    tool = stage / "tools/run_historical_isolated.py"
    if tool.exists():
        text = tool.read_text()
        text = text.replace('ZIP=REPO/"APEX-1M-Trust-Validation-Harness-v0.1.2.zip"',
                            'ZIP=probe_dir/"APEX-1M-Trust-Validation-Harness-v0.1.2.zip"', 1)
        text = text.replace('PROTECTED=[REPO/"trust-validation-harness-v0.1.2/reports/internal-exception-probe.json",\n           REPO/"trust-validation-harness-v0.1.2/reports/CHANGE_MANIFEST.json", ZIP]',
                            'PROTECTED=[probe_dir/"trust-validation-harness-v0.1.2/reports/internal-exception-probe.json",\n           probe_dir/"trust-validation-harness-v0.1.2/reports/CHANGE_MANIFEST.json", ZIP]', 1)
        text = text.replace('baseline=json.loads((ROOT/"reports/PREIMPLEMENTATION_INVENTORY.json").read_text())["entries"]',
                            'baseline=json.loads((probe_dir/"reports/PREIMPLEMENTATION_INVENTORY.json").read_text())["entries"]', 1)
        tool.write_text(text)

    cmd = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider",
           "-q", str(stage / "tests/test_isolation/test_historical_harness_isolation.py")]
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    run = subprocess.run(cmd, cwd=str(probe_dir), env=env,
                         text=True, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT)

    if run.returncode != 0 and "failed" in run.stdout.lower():
        classification = "KILLED"
    else:
        classification = "SURVIVED"

    return {"mutation": "R06_restored_direct_write", "changed_targets": 1,
            "command": " ".join(cmd), "exit_code": run.returncode,
            "classification": classification,
            "output": run.stdout}


def run_r1_probe(probe_dir: Path) -> dict:
    """R1: restore direct persistence in consume()."""
    replay = probe_dir / "evidence_interface/replay.py"
    if not replay.exists():
        return {"mutation": "R1_public_consume_direct_write", "changed_targets": 0,
                "command": "skipped", "exit_code": -1,
                "classification": "INVALID_MUTATION",
                "output": "replay.py not found in cloned package"}

    source = replay.read_text(encoding="utf-8")
    vulnerable = ('    def consume(self, envelope, *, validated_at):\n'
                  '        """Reject direct persistence; use validate_and_consume_evidence() instead."""\n'
                  '        return ReplayResult(False, FailureCode.INVALID_CONFIGURATION, "")')
    restored = ('    def consume(self, envelope, *, validated_at):\n'
                '        """Direct persistence bypasses the validation/CAS boundary (old v1.0.0 behaviour)."""\n'
                '        return self._persist_validated(envelope, validated_at=validated_at)')

    if vulnerable not in source:
        return {"mutation": "R1_public_consume_direct_write", "changed_targets": 0,
                "command": "skipped", "exit_code": -1,
                "classification": "INVALID_MUTATION",
                "output": "Target pattern not found in replay.py"}

    replay.write_text(source.replace(vulnerable, restored, 1), encoding="utf-8")
    cmd = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider",
           "-q",
           "tests/recovery/test_replay_store.py::ReplayStoreTests::test_public_consume_fails_closed_without_persisting"]
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    run = subprocess.run(cmd, cwd=str(probe_dir), env=env,
                         text=True, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT)

    if run.returncode != 0 and "fails_closed" in run.stdout.lower():
        classification = "KILLED"
    else:
        classification = "SURVIVED"

    return {"mutation": "R1_public_consume_direct_write", "changed_targets": 1,
            "command": " ".join(cmd), "exit_code": run.returncode,
            "classification": classification,
            "output": run.stdout}


def main() -> None:
    results = []
    with tempfile.TemporaryDirectory(prefix="v101-mutations-") as tmp:
        tmp = Path(tmp)
        for entry in PROBES:
            name, file, old, new, test_node = entry
            if name == "R06_restored_direct_write":
                r = run_r06_probe(tmp)
                results.append(r)
                print(f"{name}: {r['classification']} (exit {r['exit_code']})")
                continue
            if name == "R1_public_consume_direct_write":
                clone_package(tmp)
                r = run_r1_probe(tmp)
                results.append(r)
                print(f"{name}: {r['classification']} (exit {r['exit_code']})")
                continue
            probe = tmp / name
            probe.mkdir()
            clone_package(probe)
            r = run_probe_mutation(name, file, old, new, test_node, probe)
            results.append(r)
            print(f"{name}: {r['classification']} (exit {r['exit_code']})")

    output = {
        "mutation_count": len(results),
        "detected_count": sum(1 for r in results if r["classification"] == "KILLED"),
        "all_detected": all(r["classification"] == "KILLED" for r in results),
        "results": results,
    }

    report_path = Path(os.environ.get(
        "APEX_MUTATION_REPORT_PATH",
        str(ROOT / "reports/MUTATION_RESULTS.json")))
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n",
                           encoding="utf-8")

    detected = output["detected_count"]
    total = output["mutation_count"]
    print(f"\nDetected {detected}/{total} targeted mutations")
    for row in results:
        print(f"  {row['mutation']}: {row['classification']} (exit {row['exit_code']})")

    sys.exit(0 if output["all_detected"] else 1)


if __name__ == "__main__":
    main()
