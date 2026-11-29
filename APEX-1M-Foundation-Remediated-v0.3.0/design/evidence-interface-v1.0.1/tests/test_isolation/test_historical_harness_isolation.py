"""R-06: legacy v0.1.2 tests execute in a disposable extraction only."""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE=Path(__file__).resolve().parents[2]
REPO=HERE.parents[1]


class HistoricalHarnessIsolationTests(unittest.TestCase):
    @unittest.skipUnless((REPO/"APEX-1M-Trust-Validation-Harness-v0.1.2.zip").is_file(),
        "standalone package intentionally excludes historical harness release archive")
    def test_v012_regression_runs_in_disposable_copy_and_original_hashes_remain_unchanged(self):
        protected=[REPO/"trust-validation-harness-v0.1.2/reports/internal-exception-probe.json",
                   REPO/"trust-validation-harness-v0.1.2/reports/CHANGE_MANIFEST.json",
                   REPO/"APEX-1M-Trust-Validation-Harness-v0.1.2.zip"]
        before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
        tool=HERE/"tools/run_historical_isolated.py"
        with tempfile.TemporaryDirectory(prefix="historical-report-") as report_dir:
            report_path=Path(report_dir)/"HISTORICAL_V012_ISOLATION.json"
            # Run WITH APEX_HISTORICAL_REPORT_PATH set to the test's temp dir
            env=dict(os.environ,APEX_HISTORICAL_REPORT_PATH=str(report_path),PYTHONDONTWRITEBYTECODE="1")
            # Read report BEFORE the with block cleans up
            proc=subprocess.run([sys.executable,str(tool)],cwd=str(REPO),env=env,text=True,
                stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
            self.assertEqual(proc.returncode,0,proc.stdout)
            # Read report while temp dir still exists
            report=json.loads(report_path.read_text())
        after={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
        self.assertEqual(after,before)
        self.assertTrue(report["originals_unchanged"])
        self.assertTrue(report["repository_baseline_files_unchanged"])
        self.assertGreater(report["repository_baseline_count"],0)
        # When APEX_HISTORICAL_REPORT_PATH is explicitly set to a temp dir,
        # the script writes there instead of to the tracked report
        self.assertTrue(report["disposable_copy_report_was_modified"])
        self.assertTrue(report["temporary_directory_removed"])
        self.assertEqual(report["test"]["exit_code"],0)
        self.assertIn("90 passed",report["test"]["output"])
        self.assertTrue(report["test"]["historical_tests_writes_confined_to_sandbox"])

    def test_default_behavior_writes_to_temp_when_env_unset(self):
        """Test that when APEX_HISTORICAL_REPORT_PATH is not set, report goes to temp location outside repo."""
        protected=[REPO/"trust-validation-harness-v0.1.2/reports/internal-exception-probe.json",
                   REPO/"trust-validation-harness-v0.1.2/reports/CHANGE_MANIFEST.json",
                   REPO/"APEX-1M-Trust-Validation-Harness-v0.1.2.zip"]
        before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
        tool=HERE/"tools/run_historical_isolated.py"
        # Run WITHOUT setting APEX_HISTORICAL_REPORT_PATH - should write to temp outside repo
        # Remove APEX_HISTORICAL_REPORT_PATH from env if present
        env=dict(os.environ)
        env.pop("APEX_HISTORICAL_REPORT_PATH", None)
        proc=subprocess.run([sys.executable,str(tool)],cwd=str(REPO),env=env,text=True,
            stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        self.assertEqual(proc.returncode,0,proc.stdout)
        # Parse the report path from the script's JSON stdout output
        # Format: "report": "/var/folders/.../HISTORICAL_V012_ISOLATION.json"
        report_path_match = re.search(r'"report":\s*"([^"]+)"', proc.stdout)
        self.assertIsNotNone(report_path_match, "Report path should be in tool output")
        report_path_str = report_path_match.group(1)
        report_path = Path(report_path_str)
        # Verify report exists and is valid JSON (tool writes then exits; file should persist)
        self.assertTrue(report_path.exists(), f"Report should exist at {report_path}")
        report = json.loads(report_path.read_text())
        # Verify protected files unchanged
        after={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
        self.assertEqual(after,before, "Protected files should remain unchanged when env var not set")
        # Verify report content
        self.assertTrue(report["originals_unchanged"])
        self.assertTrue(report["repository_baseline_files_unchanged"])
        # Verify report indicates temp directory was removed
        self.assertIn("temporary_directory_removed", report)
        self.assertTrue(report["temporary_directory_removed"])
        # A /tmp prefix alone is insufficient: a checkout itself may live under
        # /tmp. Assert the resolved report is not contained by the repository.
        try:
            report_path.resolve().relative_to(REPO.resolve())
            is_inside_repo = True
        except ValueError:
            is_inside_repo = False
        self.assertFalse(is_inside_repo,
            f"Report path {report_path} must be outside repository {REPO}")


if __name__=="__main__": unittest.main()