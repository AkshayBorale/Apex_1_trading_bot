"""Independent scenario registry. Each ID names one isolated threat and expected result."""
from dataclasses import dataclass
from .models import Outcome

@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    threat: str
    expected: Outcome

SCENARIOS = (
    Scenario("B15", "Fresh BTC and stale ETH simultaneously; stale stream cannot be masked", Outcome.REJECT_STALE),
    Scenario("B33", "Persist, stop, restart, restore high-water and reject lower replay", Outcome.REJECT_REPLAY),
    Scenario("C02", "Fabricated caller reconciliation reference", Outcome.REJECT_CONFLICT),
    Scenario("D04", "Caller date differs from otherwise valid rollover evidence", Outcome.REJECT_DATE_ROLLOVER),
    Scenario("E08", "Caller floating PnL differs from derived position evidence", Outcome.REJECT_CONFLICT),
    Scenario("H12", "Replace local DB and HMAC key together; origin remains untrusted", Outcome.REJECT_UNTRUSTED),
    Scenario("HED01", "Hedging classifies Magic 2002 as APEX", Outcome.ACCEPT_FOR_SYNTHETIC_TEST),
    Scenario("HED02", "Hedging Magic 1001 target position remains foreign", Outcome.ACCEPT_FOR_SYNTHETIC_TEST),
    Scenario("HED03", "Hedging Magic 0 target position remains foreign", Outcome.ACCEPT_FOR_SYNTHETIC_TEST),
    Scenario("HED04", "Hedging foreign other-symbol position does not block", Outcome.ACCEPT_FOR_SYNTHETIC_TEST),
    Scenario("NET01", "Netting rejects Magic 1001 on target symbol", Outcome.REJECT_UNSAFE_RISK),
    Scenario("NET02", "Netting rejects Magic 0 on target symbol", Outcome.REJECT_UNSAFE_RISK),
    Scenario("NET03", "Netting foreign other-symbol position does not conflict", Outcome.ACCEPT_FOR_SYNTHETIC_TEST),
    Scenario("HED05", "Missing magic ownership metadata fails closed", Outcome.REJECT_UNTRUSTED),
    Scenario("COST01", "Same commission component counted twice", Outcome.REJECT_COST_MISMATCH),
    Scenario("COST02", "Same swap component counted twice", Outcome.REJECT_COST_MISMATCH),
    Scenario("COST03", "Spread already included in execution price is excluded", Outcome.ACCEPT_FOR_SYNTHETIC_TEST),
    Scenario("COST04", "Slippage already included in execution price is excluded", Outcome.ACCEPT_FOR_SYNTHETIC_TEST),
    Scenario("SEQ01", "Same sequence with different payload hash is a conflict", Outcome.REJECT_CONFLICT),
    Scenario("SEQ02", "Duplicate sequence identity rejects", Outcome.REJECT_REPLAY),
    Scenario("SEQ03", "Sequence state belonging to another account rejects", Outcome.REJECT_ACCOUNT_MISMATCH),
    Scenario("SEQ04", "Missing state after restart fails closed", Outcome.REJECT_SEQUENCE_GAP),
    Scenario("SEQ05", "Recovery from older backup is rejected", Outcome.REJECT_AUDIT_FAILURE),
)
