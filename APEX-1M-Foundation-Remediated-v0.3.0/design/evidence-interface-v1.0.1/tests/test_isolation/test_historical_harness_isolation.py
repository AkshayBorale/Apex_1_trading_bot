"""R-06: legacy v0.1.2 tests execute in a disposable extraction only."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest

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
        proc=subprocess.run([sys.executable,str(tool)],cwd=str(REPO),text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        self.assertEqual(proc.returncode,0,proc.stdout)
        after={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
        self.assertEqual(after,before)
        report=json.loads((HERE/"reports/HISTORICAL_V012_ISOLATION.json").read_text())
        self.assertTrue(report["originals_unchanged"])
        self.assertTrue(report["repository_baseline_files_unchanged"])
        self.assertGreater(report["repository_baseline_count"],0)
        self.assertTrue(report["disposable_copy_report_was_modified"])
        self.assertTrue(report["temporary_directory_removed"])
        self.assertEqual(report["test"]["exit_code"],0)
        self.assertIn("90 passed",report["test"]["output"])
        self.assertTrue(report["test"]["historical_tests_writes_confined_to_sandbox"])


if __name__=="__main__": unittest.main()
