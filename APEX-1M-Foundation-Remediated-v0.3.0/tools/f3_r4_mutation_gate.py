#!/usr/bin/env python3
"""F3-R4 replay-integrity mutation gate.

Applies isolated source mutations to disposable copies of the replay code and
verifies that the F3-R4 adversarial regression suite detects each one.

Classification (per requirement):
  KILLED     - baseline detector test passes; mutated code makes it fail.
  SURVIVED   - baseline detector test passes; mutated code still passes it.
  INVALID    - baseline detector test fails, or the mutation target is not
               found exactly once in the source.

The source tree is never modified; every probe runs in a disposable copy.
Exit code is 0 only when all 21 probes are KILLED.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # APEX-1M-Foundation-Remediated-v0.3.0

# Each probe: (mutation_id, relative file, old_string, new_string, test_node)
# Probes map to the F3-R4 adversarial areas:
#   HIGH-1  failure immutability (assign / delete / no-resume / no-duplicate /
#           engine-fault-after-partial-mutation)
#   HIGH-2  __dict__ / horizon / start-end / frozen-initialized immutability
#           and constructor re-initialization
#   MEDIUM-1 clock integrity (replacement / deletion / rewind / horizon check)
#   MEDIUM-2 exception safety and horizon enforcement (late tick / tick before
#           start / expansion / terminal recording / seen ordering)
PROBES = [
    ("R4_MUT_FAILED_ASSIGN", "app/market_data/engine.py",
     '            if name == "_failed":\n',
     '            if False and name == "_failed":\n',
     "tests/test_f3_r4_replay_integrity.py::test_high1_set_failed_on_fresh_replay_rejected"),
    ("R4_MUT_FAILED_DEL", "app/market_data/engine.py",
     "            if name in self._HORIZON_ATTRS or name in (\"_failed\", \"_failure_reason\"):\n",
     "            if name in self._HORIZON_ATTRS:\n",
     "tests/test_f3_r4_replay_integrity.py::test_high1_delete_failed_rejected"),
    ("R4_MUT_HORIZON_REASSIGN", "app/market_data/engine.py",
     '        "_horizon",\n        "_start_time",\n',
     '        "_start_time",\n',
     "tests/test_f3_r4_replay_integrity.py::test_high2_horizon_reassignment_blocked"),
    ("R4_MUT_HORIZON_DEL", "app/market_data/engine.py",
     '        "_horizon",\n        "_start_time",\n',
     '        "_start_time",\n',
     "tests/test_f3_r4_replay_integrity.py::test_high2_horizon_deletion_blocked"),
    ("R4_MUT_NO_SLOTS_DICT", "app/market_data/engine.py",
     "    __slots__ = (\n        \"symbols\",\n        \"speed\",\n        \"normalize_order\",\n        \"records\",\n        \"ticks\",\n        \"original_positions\",\n        \"index\",\n        \"paused\",\n        \"stopped\",\n        \"_horizon\",\n        \"replay_clock\",\n        \"replay_time\",\n        \"rejections\",\n        \"results\",\n        \"_seen_full\",\n        \"_initialized\",\n        \"_frozen\",\n        \"reordered_count\",\n        \"_failed\",\n        \"_failure_reason\",\n    )\n",
     "    # __slots__ removed by MUTATION: instance __dict__ is exposed\n",
     "tests/test_f3_r4_replay_integrity.py::test_high2_dict_mutation_blocked"),
    ("R4_MUT_BOUNDARY_REASSIGN", "app/market_data/engine.py",
     '        "_start_time",\n        "_end_time",\n        "start_time",\n        "end_time",\n',
     '        "start_time",\n        "end_time",\n',
     "tests/test_f3_r4_replay_integrity.py::test_high2_start_end_mutation_blocked"),
    ("R4_MUT_FROZEN_INIT_REASSIGN", "app/market_data/engine.py",
     '        "_frozen",\n        "_initialized",\n        "replay_clock",\n',
     '        "replay_clock",\n',
     "tests/test_f3_r4_replay_integrity.py::test_medium2_frozen_initialized_mutation_blocked"),
    ("R4_MUT_INITIALIZED_REINIT", "app/market_data/engine.py",
     '        if getattr(self, "_initialized", False):\n',
     '        if False and getattr(self, "_initialized", False):\n',
     "tests/test_f3_r4_replay_integrity.py::test_medium2_reinitialization_blocked"),
    ("R4_MUT_CLOCK_REASSIGN", "app/market_data/engine.py",
     '            if name in self._HORIZON_ATTRS:\n                raise AttributeError(f"{name} is immutable after replay construction")\n',
     '            if False and name in self._HORIZON_ATTRS:\n                raise AttributeError(f"{name} is immutable after replay construction")\n',
     "tests/test_f3_r4_replay_integrity.py::test_medium1_clock_replacement_blocked"),
    ("R4_MUT_CLOCK_DEL", "app/market_data/engine.py",
     '            if name in self._HORIZON_ATTRS or name in ("_failed", "_failure_reason"):\n                raise AttributeError(f"{name} is immutable after replay construction")\n        super().__delattr__(name)\n',
     '            if False and name in self._HORIZON_ATTRS or name in ("_failed", "_failure_reason"):\n                raise AttributeError(f"{name} is immutable after replay construction")\n        super().__delattr__(name)\n',
     "tests/test_f3_r4_replay_integrity.py::test_medium1_clock_deletion_blocked"),
    ("R4_MUT_CLOCK_REWIND", "app/market_data/clock.py",
     "        if value < self._now:\n            raise ValueError(\"replay clock cannot move backwards\")\n",
     "        if False and value < self._now:\n            raise ValueError(\"replay clock cannot move backwards\")\n",
     "tests/test_f3_r4_replay_integrity.py::test_medium1_standalone_clock_remains_mutable_and_monotonic"),
    ("R4_MUT_HORIZON_EXPANSION", "app/market_data/engine.py",
     "        target = min(self.end_time, self.replay_clock.now() + timedelta(microseconds=virtual_microseconds))\n",
     "        target = self.replay_clock.now() + timedelta(microseconds=virtual_microseconds)\n",
     "tests/test_f3_r4_replay_integrity.py::test_medium2_horizon_expansion_blocked"),
    ("R4_MUT_LATE_TICK", "app/market_data/engine.py",
     '        if ts > self._horizon.end_time:\n            raise ValueError(\n                f"tick at {ts} exceeds authorized replay end {self._horizon.end_time}"\n            )\n',
     '        if False and ts > self._horizon.end_time:\n            raise ValueError(\n                f"tick at {ts} exceeds authorized replay end {self._horizon.end_time}"\n            )\n',
     "tests/test_f3_r4_replay_integrity.py::test_medium2_late_tick_rejected"),
    ("R4_MUT_TICK_BEFORE_START", "app/market_data/engine.py",
     '        if ts < self._horizon.start_time:\n            raise ValueError(\n                f"tick at {ts} precedes authorized replay start {self._horizon.start_time}"\n            )\n',
     '        if False and ts < self._horizon.start_time:\n            raise ValueError(\n                f"tick at {ts} precedes authorized replay start {self._horizon.start_time}"\n            )\n',
     "tests/test_f3_r4_replay_integrity.py::test_medium2_tick_before_start_rejected"),
    ("R4_MUT_CANDLE_TERMINAL", "app/market_data/engine.py",
     '                self._terminal(ordinal, tick, "CANDLE_COMPLETION_EXCEPTION", exc)\n                raise\n',
     '                pass  # MUTATION: skip terminal on candle-completion failure\n                raise\n',
     "tests/test_f3_r4_replay_integrity.py::test_medium2_candle_completion_exception_terminal"),
    ("R4_MUT_RESULT_TERMINAL", "app/market_data/engine.py",
     '            if not getattr(self, "_failed", False):\n                self._terminal(ordinal, tick, "RESULT_RECORDING_EXCEPTION", exc)\n',
     '            if False and not getattr(self, "_failed", False):\n                self._terminal(ordinal, tick, "RESULT_RECORDING_EXCEPTION", exc)\n',
     "tests/test_f3_r4_replay_integrity.py::test_medium2_result_recording_exception_terminal"),
    ("R4_MUT_FAILED_GUARD", "app/market_data/engine.py",
     '        if getattr(self, "_failed", False):\n            raise RuntimeError(\n                "replay is in terminal failed state; no further advancement permitted"\n            )\n        if self.index >= len(self.records):\n',
     '        if False and getattr(self, "_failed", False):\n            raise RuntimeError(\n                "replay is in terminal failed state; no further advancement permitted"\n            )\n        if self.index >= len(self.records):\n',
     "tests/test_f3_r4_replay_integrity.py::test_high1_no_resume_after_terminal_failure"),
    ("R4_MUT_SEEN_FULL_ORDERING", "app/market_data/engine.py",
     "            else:\n                try:\n                    result = engine.ingest_replay_tick(tick, self.replay_clock.now())\n",
     "            else:\n                self._seen_full[stream].add(fingerprint)\n                try:\n                    result = engine.ingest_replay_tick(tick, self.replay_clock.now())\n",
     "tests/test_f3_r4_replay_integrity.py::test_high1_no_duplicate_relabel_after_failed_tick"),
    ("R4_MUT_ENGINE_TERMINAL", "app/market_data/engine.py",
     '                    self._terminal(ordinal, tick, "ENGINE_EXCEPTION", exc)\n                    raise\n',
     '                    raise  # MUTATION: skip terminal on engine failure\n',
     "tests/test_f3_r4_replay_integrity.py::test_high1_engine_exception_after_partial_mutation"),
    ("R4_MUT_SUBCLASS", "app/market_data/engine.py",
     '        "_horizon",\n        "_start_time",\n',
     '        "_start_time",\n',
     "tests/test_f3_r4_replay_integrity.py::test_medium2_subclass_cannot_widen_horizon"),
    ("R4_MUT_INITIALIZED_REASSIGN", "app/market_data/engine.py",
     '        "_frozen",\n        "_initialized",\n        "replay_clock",\n',
     '        "_frozen",\n        "replay_clock",\n',
     "tests/test_f3_r4_replay_integrity.py::test_medium2_frozen_initialized_mutation_blocked"),
]


def clone_tree(dst: Path) -> None:
    shutil.copytree(ROOT / "app", dst / "app")
    tests_dst = dst / "tests"
    tests_dst.mkdir(exist_ok=True)
    (tests_dst / "__init__.py").write_text("", encoding="utf-8")
    shutil.copy2(ROOT / "tests" / "test_f3_r4_replay_integrity.py", tests_dst / "test_f3_r4_replay_integrity.py")
    (dst / "reports").mkdir(parents=True, exist_ok=True)


def run_probe(mutation_id: str, file: str, old: str, new: str,
              test_node: str, probe_dir: Path) -> dict:
    target = probe_dir / file
    source = target.read_text(encoding="utf-8")
    if old not in source:
        return {"mutation": mutation_id, "file": file, "changed_targets": 0,
                "command": "not applied", "exit_code": -1,
                "classification": "INVALID_MUTATION",
                "output": "mutation target not found in source"}

    cmd = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", test_node]
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")

    # Baseline: detector must pass on unmutated code.
    baseline = subprocess.run(cmd, cwd=str(probe_dir), env=env,
                              text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if baseline.returncode != 0:
        return {"mutation": mutation_id, "file": file, "changed_targets": 0,
                "command": " ".join(cmd), "exit_code": baseline.returncode,
                "classification": "INVALID_MUTATION",
                "output": "BASELINE FAILED; mutation not evaluated\n" + baseline.stdout}

    changed = source.count(old)
    target.write_text(source.replace(old, new, 1), encoding="utf-8")
    if changed != 1:
        return {"mutation": mutation_id, "file": file, "changed_targets": changed,
                "command": " ".join(cmd), "exit_code": -1,
                "classification": "INVALID_MUTATION",
                "output": f"Expected exactly one changed target; got {changed}"}

    run = subprocess.run(cmd, cwd=str(probe_dir), env=env,
                         text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    # Detector passes on baseline, fails on mutation => KILLED.
    if run.returncode != 0:
        classification = "KILLED"
    else:
        classification = "SURVIVED"
    return {"mutation": mutation_id, "file": file, "changed_targets": 1,
            "command": " ".join(cmd), "exit_code": run.returncode,
            "classification": classification,
            "baseline_exit_code": baseline.returncode,
            "output": run.stdout}


def main() -> None:
    results = []
    with tempfile.TemporaryDirectory(prefix="apex-f3r4-mutation-") as tmp:
        tmp = Path(tmp)
        for entry in PROBES:
            mutation_id, file, old, new, test_node = entry
            probe = tmp / mutation_id
            probe.mkdir()
            clone_tree(probe)
            r = run_probe(mutation_id, file, old, new, test_node, probe)
            results.append(r)
            print(f"{mutation_id}: {r['classification']} (exit {r['exit_code']})")
            if r["classification"] != "KILLED":
                print((r.get("output") or "")[-1200:])

    detected = [r for r in results if r["classification"] == "KILLED"]
    output = {
        "mutation_count": len(results),
        "detected_count": len(detected),
        "all_detected": all(r["classification"] == "KILLED" for r in results),
        "results": results,
    }
    report_override = os.environ.get("APEX_MUTATION_REPORT_PATH")
    report_path = Path(report_override) if report_override else ROOT / "reports" / "f3_r4_mutation_report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n",
                           encoding="utf-8")
    print(f"\nDetected {len(detected)}/{len(results)} targeted mutations")
    print(f"Report: {report_path}")
    sys.exit(0 if output["all_detected"] else 1)

if __name__ == "__main__":
    main()