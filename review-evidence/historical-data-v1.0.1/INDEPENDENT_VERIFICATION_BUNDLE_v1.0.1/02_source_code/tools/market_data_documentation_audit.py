"""Small offline consistency check for Market Data remediation documentation."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHECKS = {
    "architecture documents injected live and explicit replay clocks": (
        "MARKET_DATA_ARCHITECTURE.md", ("injected engine clock", "spread_at_replay_time", "load_metadata_versions"),
    ),
    "quality rules document M5 policy and snapshot provenance": (
        "MARKET_DATA_QUALITY_RULES.md", ("require_m5", "source IDs", "strategy_eligible"),
    ),
    "CSV format documents retained sequence state": (
        "MARKET_DATA_SOURCE_FORMAT.md", ("last non-null sequence", "do not erase"),
    ),
    "final audit closes MD-11 through MD-27": (
        "MARKET_DATA_FINAL_COMPLETENESS_AUDIT.md", tuple(f"MD-{finding}" for finding in range(11, 28)),
    ),
    "change summary records MD-21 through MD-27 and package": (
        "MARKET_DATA_CHANGE_SUMMARY.md", ("MD-21", "MD-27", "APEX-1M-Market-Data-Engine-v1.0.3-MD21-27.zip"),
    ),
    "public regression tests cover MD-21 through MD-26": (
        "tests/test_market_data_v104_remediation.py", tuple(f"test_md{finding}" for finding in range(21, 27)),
    ),
}


def main():
    failures = []
    for title, (relative, required) in CHECKS.items():
        text = (ROOT / relative).read_text(encoding="utf-8")
        missing = [value for value in required if value not in text]
        if missing:
            failures.append((title, missing))
            print(f"FAIL | {title} | missing: {', '.join(missing)}")
        else:
            print(f"PASS | {title}")
    print(f"RESULT: {'FAIL' if failures else 'PASS'} — {len(CHECKS) - len(failures)}/{len(CHECKS)} checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
