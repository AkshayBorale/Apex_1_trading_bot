from decimal import Decimal
from harness.drawdown_scenarios import validate_risk
from harness.models import Outcome

def test_half_percent_boundary_uses_decimal():
    args=dict(equity=Decimal("10000"),proposed_risk=Decimal("50"),account_day_start=Decimal("10000"),account_current=Decimal("10000"),apex_day_start=Decimal("10000"),apex_realized=Decimal("0"),apex_floating=Decimal("0"),commission=Decimal("0"),swap=Decimal("0"),positions=[],trades_today=0,loss_streak=0,now_minute=0,cooldown_until_minute=0,spread=Decimal("1"),stop_distance=Decimal("10"))
    assert validate_risk(**args).outcome is Outcome.ACCEPT_FOR_SYNTHETIC_TEST
