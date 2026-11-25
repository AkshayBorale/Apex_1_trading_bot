"""Fixed fictional fixtures; no machine clock, randomness, network, or real IDs."""
from datetime import datetime, timezone
from decimal import Decimal
from .models import AccountSnapshot, EvidenceClass, SyntheticClock

UTC = timezone.utc
FIXED_NOW = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)


def clock():
    return SyntheticClock(FIXED_NOW)


def account(**overrides):
    fields = dict(evidence_id="SYNTH_EVIDENCE_001", account_id="SYNTH_ACCOUNT_001",
                  broker_server_id="SYNTH_SERVER_001", account_currency="USD",
                  balance=Decimal("10000"), equity=Decimal("10000"), margin=Decimal("0"),
                  free_margin=Decimal("10000"), floating_pnl=Decimal("0"),
                  snapshot_timestamp=FIXED_NOW, broker_timestamp=FIXED_NOW,
                  broker_trade_date=FIXED_NOW.date(), sequence_number=1,
                  completeness_status="COMPLETE_WITH_FIXTURE_PROOF",
                  evidence_class=EvidenceClass.UNTRUSTED_CALLER_INPUT,
                  source_identifier="SYNTH_SOURCE_001", payload_hash="a"*64)
    fields.update(overrides)
    return AccountSnapshot(**fields)
