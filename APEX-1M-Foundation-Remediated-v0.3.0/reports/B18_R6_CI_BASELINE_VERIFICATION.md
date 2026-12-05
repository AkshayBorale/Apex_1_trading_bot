# B-18 R6 exact-head concurrency baseline verification

**Purpose:** Trigger the canonical offline CI suite against the B-18 R6 source snapshot so the R7 concurrency/integrity failures can be attributed against a known baseline.

- Source baseline: `remediation/b18-r6-complete-identity-enforcement`
- Source baseline commit: `434ac232988a14631f24dcee6deb11747e242262`
- This verification branch contains no application or test-source changes.
- The only added file is this CI provenance note.

Do not merge this verification-only branch. The CI result is evidence for comparison, not a release approval or Phase 0 acceptance.
