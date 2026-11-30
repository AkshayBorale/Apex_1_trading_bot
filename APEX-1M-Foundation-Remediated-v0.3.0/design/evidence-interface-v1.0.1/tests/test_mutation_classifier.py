"""Regression tests for strict mutation-probe JUnit classification."""
from types import SimpleNamespace
import unittest

from tools.mutation_checks import healthy_baseline, intended_junit_failure


class MutationClassifierTests(unittest.TestCase):
    node = "tests/replay_v101/test_unchanged_snapshots.py::UnchangedSnapshotReplayTests::test_persistence_layer_rejects_sequence_gap"

    def report(self, *, name="test_persistence_layer_rejects_sequence_gap",
               classname="tests.replay_v101.test_unchanged_snapshots.UnchangedSnapshotReplayTests",
               failures=0, errors=0, skipped=0, failure_text=""):
        case = {
            "name": name, "classname": classname,
            "failure_count": failures, "error_count": errors,
            "skipped_count": skipped, "failure_text": failure_text,
        }
        return {
            "junit_valid": True, "testcase_count": 1,
            "failure_count": failures, "error_count": errors,
            "skipped_count": skipped, "cases": [case],
        }

    def test_healthy_baseline_requires_named_test_to_execute(self):
        run = SimpleNamespace(returncode=0)
        self.assertTrue(healthy_baseline(run, self.report(), self.node))
        self.assertFalse(healthy_baseline(
            run, self.report(skipped=1), self.node))
        self.assertFalse(healthy_baseline(
            run, self.report(errors=1), self.node))
        self.assertFalse(healthy_baseline(
            run, self.report(name="a_different_test"), self.node))

    def test_killed_requires_one_named_assertion_with_expected_marker(self):
        report = self.report(
            failures=1,
            failure_text="AssertionError: Expected persistence-layer sequence-gap rejection; got None",
        )
        self.assertTrue(intended_junit_failure(
            report, self.node,
            "Expected persistence-layer sequence-gap rejection; got None"))

    def test_setup_errors_and_unrelated_failures_are_not_killed(self):
        marker = "Expected persistence-layer sequence-gap rejection; got None"
        self.assertFalse(intended_junit_failure(
            self.report(errors=1, failure_text=marker), self.node, marker))
        self.assertFalse(intended_junit_failure(
            self.report(failures=1, failure_text="AssertionError: setup failed"),
            self.node, marker))
        self.assertFalse(intended_junit_failure(
            self.report(failures=2, failure_text="AssertionError: " + marker),
            self.node, marker))
        self.assertFalse(intended_junit_failure(
            self.report(name="different_test", failures=1,
                        failure_text="AssertionError: " + marker),
            self.node, marker))


if __name__ == "__main__":
    unittest.main()
