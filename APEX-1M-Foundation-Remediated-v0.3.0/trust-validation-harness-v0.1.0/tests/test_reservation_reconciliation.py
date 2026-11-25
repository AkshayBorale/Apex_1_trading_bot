import pytest
from harness.scenario_catalog import catalog, probe
@pytest.mark.parametrize("case", [c for c in catalog() if c.test_id.startswith("C")], ids=lambda c:c.test_id)
def test_reservation_scenarios(case): assert probe(case) is case.expected
