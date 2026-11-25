import pytest
from harness.scenario_catalog import catalog, probe
@pytest.mark.parametrize("case", [c for c in catalog() if c.test_id in {f"B{i:02}" for i in range(37,51)}], ids=lambda c:c.test_id)
def test_completeness_scenarios(case): assert probe(case) is case.expected
