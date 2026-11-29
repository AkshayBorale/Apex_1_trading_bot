#!/usr/bin/env python3
"""Run isolated mutation probes against disposable package copies.

The original source tree is never modified. Reports default to a unique
file in the operating-system temporary directory; CI may supply an explicit
APEX_MUTATION_REPORT_PATH.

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
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # design/evidence-interface-v1.0.1
REPO = ROOT.parents[1]                               # APEX-1M-Foundation-Remediated-v0.3.0


# ---------------------------------------------------------------------------
# 21 PROBES – each is (name, file, old_string, new_string, test_node)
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

    # R01_nonce_uniqueness: disable the replayed-nonce guard.
    ("R01_nonce_uniqueness", "recovery.py",
     "if nonce_used:\n            return FailureCode.RECOVERY_NONCE_REPLAY",
     "if False and nonce_used:\n            return FailureCode.RECOVERY_NONCE_REPLAY",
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

    # Direct persistence guard probes: each bypasses exactly one guard.
    ("R04_sequence_rollback_guard", "replay.py",
     "if envelope.sequence_number <= high:",
     "if False and envelope.sequence_number <= high:  # MUTATION",
     "tests/replay_v101/test_unchanged_snapshots.py::UnchangedSnapshotReplayTests::test_persistence_rejects_sequence_rollback"),
    ("R04_capture_timestamp_monotonicity", "replay.py",
     "if row and (envelope.capture_timestamp <= row[1] or envelope.broker_trade_date < row[2]):",
     "if False and row and (envelope.capture_timestamp <= row[1] or envelope.broker_trade_date < row[2]):  # MUTATION",
     "tests/replay_v101/test_unchanged_snapshots.py::UnchangedSnapshotReplayTests::test_persistence_rejects_non_monotonic_capture_timestamp"),
    ("R04_validation_timestamp_monotonicity", "replay.py",
     "if row and parse_timestamp(validated_at) <= parse_timestamp(row[3]):",
     "if False and row and parse_timestamp(validated_at) <= parse_timestamp(row[3]):  # MUTATION",
     "tests/replay_v101/test_unchanged_snapshots.py::UnchangedSnapshotReplayTests::test_persistence_rejects_non_monotonic_validation_timestamp"),
    ("R04_ready_state_gate", "replay.py",
     'if state is None or state[0] != "READY":',
     'if False and (state is None or state[0] != "READY"):  # MUTATION',
     "tests/replay_v101/test_unchanged_snapshots.py::UnchangedSnapshotReplayTests::test_persistence_requires_ready_recovery_state"),
    ("R04_checkpoint_anchor_digest", "replay.py",
     'if not hmac.compare_digest(current, checkpoint["database_sha256"]) or not hmac.compare_digest(current, prior_anchor.database_sha256):',
     'if False:  # MUTATION: bypass checkpoint and anchor digest comparison',
     "tests/replay_v101/test_unchanged_snapshots.py::UnchangedSnapshotReplayTests::test_persistence_fails_closed_on_checkpoint_digest_mismatch"),
    ("R04_anchor_advance_failure", "replay.py",
     "if not self._advance_anchor(prior_anchor, digest):",
     "if False and not self._advance_anchor(prior_anchor, digest):  # MUTATION",
     "tests/replay_v101/test_unchanged_snapshots.py::UnchangedSnapshotReplayTests::test_persistence_fails_closed_when_anchor_advance_is_refused"),
    ("R04_validated_at_parse", "replay.py",
     "            parse_timestamp(validated_at)\n",
     "            pass  # MUTATION: skip validation timestamp parsing\n",
     "tests/replay_v101/test_unchanged_snapshots.py::UnchangedSnapshotReplayTests::test_persistence_rejects_invalid_validation_timestamp"),

    # R05_key_validity_windows: neutralise all four validity window checks.
    ("R05_key_validity_windows", "recovery.py",
     "if now < key_from:\n            return FailureCode.RECOVERY_KEY_NOT_YET_VALID\n        if now >= key_until:\n            return FailureCode.RECOVERY_KEY_EXPIRED\n        if issued < key_from:\n            return FailureCode.RECOVERY_KEY_NOT_YET_VALID\n        if issued >= key_until:\n            return FailureCode.RECOVERY_KEY_EXPIRED",
     "if False:\n            return FailureCode.RECOVERY_KEY_NOT_YET_VALID\n        if False:\n            return FailureCode.RECOVERY_KEY_EXPIRED\n        if False:\n            return FailureCode.RECOVERY_KEY_NOT_YET_VALID\n        if False:\n            return FailureCode.RECOVERY_KEY_EXPIRED",
     "tests/recovery/test_recovery_state_machine.py::RecoveryKeyRegistryTests::test_key_validity_and_permit_validity_windows_are_independent"),

    # R05_issuer_key_binding: bypass the trusted-issuer allowlist independently of R01.
    ("R05_issuer_key_binding", "recovery.py",
     "if expected_issuer not in {key.issuer_id for key in trust_configuration.keys}:",
     "if False and expected_issuer not in {key.issuer_id for key in trust_configuration.keys}:  # R05 MUTATION",
     "tests/recovery/test_recovery_state_machine.py::RecoveryAuthorizationTests::test_untrusted_issuer_matching_context_is_rejected"),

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


def run_pytest(cmd: list, *, cwd: Path, env: dict, junit_path: Path):
    """Run one pytest invocation and parse structured JUnit results."""
    full_cmd = cmd + ["--junitxml", str(junit_path)]
    run = subprocess.run(full_cmd, cwd=str(cwd), env=env, text=True,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    report = {"testcase_count": 0, "failure_count": 0, "error_count": 0,
              "skipped_count": 0, "cases": [], "junit_valid": False}
    try:
        root = ET.parse(junit_path).getroot()
        cases = []
        for case in root.iter("testcase"):
            failures = [node for node in case if node.tag == "failure"]
            errors = [node for node in case if node.tag == "error"]
            skipped = [node for node in case if node.tag == "skipped"]
            failure_text = "\\n".join(
                node.attrib.get("message", "") + "\\n" + (node.text or "")
                for node in failures)
            cases.append({
                "name": case.attrib.get("name"),
                "classname": case.attrib.get("classname"),
                "failure_count": len(failures),
                "error_count": len(errors),
                "skipped_count": len(skipped),
                "failure_text": failure_text,
            })
        report.update({
            "testcase_count": len(cases),
            "failure_count": sum(case["failure_count"] for case in cases),
            "error_count": sum(case["error_count"] for case in cases),
            "skipped_count": sum(case["skipped_count"] for case in cases),
            "cases": cases,
            "junit_valid": True,
        })
    except (ET.ParseError, OSError, ValueError):
        pass
    return run, report


def _matching_cases(report: dict, test_node: str) -> list:
    parts = test_node.split("::")
    name = parts[-1]
    matches = [case for case in report.get("cases", []) if case["name"] == name]
    if len(parts) >= 3:
        matches = [case for case in matches
                   if (case["classname"] or "").endswith(parts[-2])]
    return matches


def healthy_baseline(run, report: dict, test_node: str) -> bool:
    """A baseline is healthy only if the named test ran and nothing failed/skipped."""
    return (run.returncode == 0 and report.get("junit_valid")
            and report["testcase_count"] >= 1
            and report["failure_count"] == 0
            and report["error_count"] == 0
            and report["skipped_count"] == 0
            and len(_matching_cases(report, test_node)) == 1)


def intended_junit_failure(report: dict, test_node: str, expected_marker: str) -> bool:
    """Require exactly one assertion failure in the specifically named test case."""
    if not report.get("junit_valid"):
        return False
    if (report["failure_count"] != 1 or report["error_count"] != 0
            or report["skipped_count"] != 0):
        return False
    matches = _matching_cases(report, test_node)
    if len(matches) != 1:
        return False
    case = matches[0]
    failure_text = case["failure_text"]
    return (case["failure_count"] == 1 and case["error_count"] == 0
            and case["skipped_count"] == 0
            and "AssertionError" in failure_text
            and expected_marker in failure_text)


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
    baseline, baseline_junit = run_pytest(
        cmd, cwd=probe_dir, env=env, junit_path=probe_dir / "baseline.junit.xml")
    if not healthy_baseline(baseline, baseline_junit, test_node):
        return {"mutation": name, "changed_targets": 0,
                "command": " ".join(cmd), "exit_code": baseline.returncode,
                "classification": "INVALID_MUTATION", "baseline_junit": baseline_junit,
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

    run, junit = run_pytest(
        cmd, cwd=probe_dir, env=env, junit_path=probe_dir / "mutated.junit.xml")

    expected_marker = {
        "R01_signature_verification": "AssertionError: unexpectedly None",
        "R01_issuer_check": "AssertionError: unexpectedly None",
        "R01_nonce_uniqueness": "FailureCode.PERSISTENCE_FAILURE",
        "R02_positive_volume_check": "AssertionError: True is not false",
        "R03_current_day_date_equality": "BROKER_DATE_MISMATCH'> not found in ()",
        "R03_historical_risk_purpose": "HISTORICAL_EVIDENCE_NOT_ALLOWED_FOR_CURRENT_RISK'> not found in ()",
        "R04_evidence_id_uniqueness": "got FailureCode.REPLAY_DETECTED",
        "R04_capture_id_uniqueness": "got FailureCode.REPLAY_DETECTED",
        "R04_sequence_progression": "Expected persistence-layer sequence-gap rejection; got None",
        "R04_sequence_rollback_guard": "FailureCode.SEQUENCE_GAP: 'SEQUENCE_GAP'> != <FailureCode.SEQUENCE_ROLLBACK",
        "R04_capture_timestamp_monotonicity": "None != <FailureCode.SEQUENCE_ROLLBACK",
        "R04_validation_timestamp_monotonicity": "None != <FailureCode.SEQUENCE_ROLLBACK",
        "R04_ready_state_gate": "None != <FailureCode.RECOVERY_REQUIRED",
        "R04_checkpoint_anchor_digest": "None != <FailureCode.RECOVERY_REQUIRED",
        "R04_anchor_advance_failure": "None != <FailureCode.RECOVERY_REQUIRED",
        "R04_validated_at_parse": "None != <FailureCode.INVALID_TIMESTAMP",
        "R05_key_validity_windows": "RECOVERY_KEY_NOT_YET_VALID",
        "R05_issuer_key_binding": "FailureCode.RECOVERY_KEY_UNKNOWN: 'RECOVERY_KEY_UNKNOWN'> != <FailureCode.RECOVERY_ISSUER_MISMATCH",
        "R05_revoked_key_status": "RECOVERY_KEY_DISABLED",
    }.get(name)
    intended_failure = (
        run.returncode != 0 and expected_marker is not None
        and intended_junit_failure(junit, test_node, expected_marker)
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
            "baseline_junit": baseline_junit, "mutated_junit": junit,
            "expected_failure_marker": expected_marker,
            "output": run.stdout}


def run_r06_probe(probe_dir: Path) -> dict:
    """R06: test that historical reports cannot be written into the checkout."""
    harness_zip = REPO / "APEX-1M-Trust-Validation-Harness-v0.1.2.zip"
    if not harness_zip.is_file():
        return {"mutation": "R06_restored_direct_write", "changed_targets": 0,
                "command": "not run", "exit_code": -1,
                "classification": "INVALID_MUTATION",
                "output": f"Required harness ZIP missing: {harness_zip}"}

    stage = probe_dir / "design/evidence-interface-v1.0.1"
    shutil.copytree(ROOT, stage, ignore=shutil.ignore_patterns(
        "__pycache__", ".pytest_cache", "v101-mutations-*"))
    staged_zip = probe_dir / harness_zip.name
    shutil.copy2(harness_zip, staged_zip)
    with zipfile.ZipFile(staged_zip) as archive:
        archive.extractall(probe_dir)

    protected = ["trust-validation-harness-v0.1.2/reports/internal-exception-probe.json",
                 "trust-validation-harness-v0.1.2/reports/CHANGE_MANIFEST.json",
                 staged_zip.name]
    import hashlib
    rows = []
    for rel in protected:
        item = probe_dir / rel
        if not item.is_file():
            return {"mutation": "R06_restored_direct_write", "changed_targets": 0,
                    "command": "not run", "exit_code": -1,
                    "classification": "INVALID_MUTATION",
                    "output": f"Required disposable baseline file missing: {rel}"}
        rows.append({"path": rel, "sha256": hashlib.sha256(item.read_bytes()).hexdigest(),
                     "size_bytes": item.stat().st_size, "classification": "MUTATION_SANDBOX"})
    (stage / "reports/PREIMPLEMENTATION_INVENTORY.json").write_text(
        json.dumps({"entries": rows}, indent=2), encoding="utf-8")

    test_node = (str(stage / "tests/test_isolation/test_historical_harness_isolation.py")
                 + "::HistoricalHarnessIsolationTests::test_default_behavior_writes_to_temp_when_env_unset")
    cmd = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", test_node]
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    env.pop("APEX_HISTORICAL_REPORT_PATH", None)
    baseline, baseline_junit = run_pytest(
        cmd, cwd=probe_dir, env=env, junit_path=probe_dir / "r06-baseline.junit.xml")
    if not healthy_baseline(baseline, baseline_junit, test_node):
        return {"mutation": "R06_restored_direct_write", "changed_targets": 0,
                "command": " ".join(cmd), "exit_code": baseline.returncode,
                "classification": "INVALID_MUTATION", "baseline_junit": baseline_junit,
                "output": "R06 BASELINE FAILED; mutation not evaluated\\n" + baseline.stdout}

    tool = stage / "tools/run_historical_isolated.py"
    source = tool.read_text(encoding="utf-8")
    old = "out=Path(generated)"
    new = 'out=ROOT/"reports/HISTORICAL_V012_ISOLATION.json"  # intentional R06 mutation'
    if old not in source:
        return {"mutation": "R06_restored_direct_write", "changed_targets": 0,
                "command": " ".join(cmd), "exit_code": -1,
                "classification": "INVALID_MUTATION",
                "output": "R06 report-isolation mutation target not found"}
    tool.write_text(source.replace(old, new, 1), encoding="utf-8")
    mutated, mutated_junit = run_pytest(
        cmd, cwd=probe_dir, env=env, junit_path=probe_dir / "r06-mutated.junit.xml")
    marker = "must be outside repository"
    intended = (mutated.returncode != 0 and
                intended_junit_failure(mutated_junit, test_node, marker))
    classification = "KILLED" if intended else (
        "SURVIVED" if mutated.returncode == 0 else "INVALID_MUTATION")
    return {"mutation": "R06_restored_direct_write", "changed_targets": 1,
            "command": " ".join(cmd), "exit_code": mutated.returncode,
            "baseline_exit_code": baseline.returncode,
            "baseline_junit": baseline_junit, "mutated_junit": mutated_junit,
            "expected_failure_marker": marker,
            "classification": classification, "output": mutated.stdout}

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

    cmd = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider",
           "-q", "tests/recovery/test_replay_store.py::ReplayStoreTests::test_public_consume_fails_closed_without_persisting"]
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    baseline, baseline_junit = run_pytest(
        cmd, cwd=probe_dir, env=env, junit_path=probe_dir / "r1-baseline.junit.xml")
    if not healthy_baseline(baseline, baseline_junit, cmd[-1]):
        return {"mutation": "R1_public_consume_direct_write", "changed_targets": 0,
                "command": " ".join(cmd), "exit_code": baseline.returncode,
                "classification": "INVALID_MUTATION", "baseline_junit": baseline_junit,
                "output": "R1 BASELINE FAILED; mutation not evaluated\\n" + baseline.stdout}

    replay.write_text(source.replace(vulnerable, restored, 1), encoding="utf-8")
    run, mutated_junit = run_pytest(
        cmd, cwd=probe_dir, env=env, junit_path=probe_dir / "r1-mutated.junit.xml")
    intended = (run.returncode != 0 and
                intended_junit_failure(mutated_junit, cmd[-1],
                    "assertFalse(result.accepted)"))
    classification = "KILLED" if intended else (
        "SURVIVED" if run.returncode == 0 else "INVALID_MUTATION")
    return {"mutation": "R1_public_consume_direct_write", "changed_targets": 1,
            "command": " ".join(cmd), "exit_code": run.returncode,
            "baseline_exit_code": baseline.returncode,
            "baseline_junit": baseline_junit, "mutated_junit": mutated_junit,
            "expected_failure_marker": "assertFalse(result.accepted)",
            "classification": classification, "output": run.stdout}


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
                if r["classification"] != "KILLED":
                    print(r.get("output", "")[-1600:])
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
            if r["classification"] != "KILLED":
                print(r.get("output", "")[-1600:])

    output = {
        "mutation_count": len(results),
        "detected_count": sum(1 for r in results if r["classification"] == "KILLED"),
        "all_detected": all(r["classification"] == "KILLED" for r in results),
        "results": results,
    }

    report_override = os.environ.get("APEX_MUTATION_REPORT_PATH")
    if report_override:
        report_path = Path(report_override)
    else:
        fd, generated = tempfile.mkstemp(prefix="apex-mutation-results-", suffix=".json")
        os.close(fd)
        report_path = Path(generated)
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
